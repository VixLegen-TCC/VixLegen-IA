"""Índice vetorial local em SQLite com recuperação híbrida."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
import sqlite3
import unicodedata

from .documents import CHUNKER_VERSION, Chunk


@dataclass(frozen=True)
class Hit:
    filename: str
    page: int | None
    text: str
    score: float
    semantic_score: float
    lexical_score: float
    section: str | None = None


# Stopwords comuns em português. Termos jurídicos relevantes, como "direitos",
# "civil", "artigo" e números de artigos, são mantidos.
_STOPWORDS = {
    "a", "as", "o", "os", "um", "uma", "uns", "umas", "de", "da", "das",
    "do", "dos", "em", "no", "na", "nos", "nas", "por", "para", "com",
    "sem", "sob", "sobre", "que", "qual", "quais", "como", "quando", "onde",
    "porque", "e", "ou", "mas", "se", "ao", "aos", "ser", "sao", "foi",
    "foram", "era", "eram", "ter", "tem", "ha", "nao", "sim", "meu", "minha",
    "seu", "sua", "isso", "essa", "esse", "este", "esta", "estes", "estas",
    "aquele", "aquela", "aqueles", "aquelas", "eu", "voce", "voces", "ele",
    "ela", "eles", "elas", "lhe", "lhes",
}
_TOKEN_RE = re.compile(r"[a-z0-9]+", re.IGNORECASE)


def _normalize(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in normalized if not unicodedata.combining(ch))


def _stem_token(token: str) -> str:
    """Mantém a forma exata para não colapsar conceitos jurídicos distintos.

    Exemplo importante: "direitos civis" não pode virar "direito civil",
    pois o primeiro pode se referir a direitos da pessoa e o segundo ao ramo
    do Direito Civil ou à matéria de competência legislativa.
    """
    return token


def _tokens(text: str) -> list[str]:
    result = []
    for raw_token in _TOKEN_RE.findall(_normalize(text)):
        token = _stem_token(raw_token)
        if token not in _STOPWORDS and (len(token) > 1 or token.isdigit()):
            result.append(token)
    return result


def cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b):
        raise ValueError("Dimensões de embeddings diferentes. Recrie o índice.")
    aa = math.sqrt(sum(x * x for x in a))
    bb = math.sqrt(sum(x * x for x in b))
    if aa == 0 or bb == 0:
        return 0.0
    return sum(x * y for x, y in zip(a, b)) / (aa * bb)


class SQLiteStore:
    def __init__(self, path: str):
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS metadata (
                    key TEXT PRIMARY KEY, value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    filename TEXT UNIQUE NOT NULL,
                    sha256 TEXT NOT NULL,
                    chunker_version TEXT NOT NULL DEFAULT '',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    chunk_no INTEGER NOT NULL,
                    page INTEGER,
                    section TEXT,
                    content TEXT NOT NULL,
                    embedding TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_chunks_document ON chunks(document_id);
            """)
            # Migração não destrutiva do banco antigo.
            document_columns = {row[1] for row in db.execute("PRAGMA table_info(documents)")}
            if "chunker_version" not in document_columns:
                db.execute("ALTER TABLE documents ADD COLUMN chunker_version TEXT NOT NULL DEFAULT ''")
            chunk_columns = {row[1] for row in db.execute("PRAGMA table_info(chunks)")}
            if "section" not in chunk_columns:
                db.execute("ALTER TABLE chunks ADD COLUMN section TEXT")

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=30)
        db.execute("PRAGMA foreign_keys = ON")
        return db

    def _model(self, db) -> str | None:
        row = db.execute("SELECT value FROM metadata WHERE key='embedding_model'").fetchone()
        return row[0] if row else None

    def ensure_model(self, name: str) -> None:
        with self._connect() as db:
            current = self._model(db)
            if current is not None and current != name:
                raise ValueError(
                    f"O índice foi gerado com '{current}', não com '{name}'. "
                    "Reindexe os documentos em outro banco (RAG_DB_PATH)."
                )

    def is_unchanged(self, filename: str, checksum: str) -> bool:
        with self._connect() as db:
            row = db.execute(
                "SELECT sha256, chunker_version FROM documents WHERE filename=?", (filename,)
            ).fetchone()
        # Documentos do índice antigo têm versão vazia e serão reprocessados uma vez.
        return row is not None and row[0] == checksum and row[1] == CHUNKER_VERSION

    def replace(self, filename: str, checksum: str, chunks: list[Chunk],
                embeddings: list[list[float]], model_name: str) -> None:
        if len(chunks) != len(embeddings) or not chunks:
            raise ValueError("Chunks e embeddings inválidos.")
        with self._connect() as db:
            current = self._model(db)
            if current is not None and current != model_name:
                raise ValueError("Modelo de embeddings mudou. Use outro RAG_DB_PATH.")
            db.execute(
                "INSERT OR IGNORE INTO metadata(key, value) VALUES('embedding_model', ?)",
                (model_name,),
            )
            db.execute("DELETE FROM documents WHERE filename=?", (filename,))
            cur = db.execute(
                "INSERT INTO documents(filename, sha256, chunker_version) VALUES(?, ?, ?)",
                (filename, checksum, CHUNKER_VERSION),
            )
            doc_id = cur.lastrowid
            db.executemany(
                """INSERT INTO chunks
                   (document_id, chunk_no, page, section, content, embedding)
                   VALUES(?, ?, ?, ?, ?, ?)""",
                [(doc_id, i, chunk.page, chunk.section, chunk.text, json.dumps(embedding))
                 for i, (chunk, embedding) in enumerate(zip(chunks, embeddings))],
            )

    def count_chunks(self) -> int:
        with self._connect() as db:
            return db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]

    def documents(self) -> list[dict]:
        with self._connect() as db:
            rows = db.execute("""
                SELECT d.filename, d.sha256, COUNT(c.id) AS chunks
                FROM documents d LEFT JOIN chunks c ON d.id=c.document_id
                GROUP BY d.id ORDER BY d.filename
            """).fetchall()
        return [{"arquivo": row[0], "sha256": row[1], "trechos": row[2]} for row in rows]

    @staticmethod
    def _lexical_scores(query_text: str, contents: list[str]) -> list[float]:
        """Pontua correspondência lexical sem tratar singular/plural como idênticos.

        A cobertura usa peso igual por termo: um único termo raro não pode
        produzir sozinho uma pontuação quase perfeita. BM25 entra apenas como
        ajuste de frequência, e a frase exata recebe um pequeno bônus.
        """
        original_query_terms = list(dict.fromkeys(_tokens(query_text)))
        query_terms = list(original_query_terms)
        normalized_query = _normalize(query_text)
        # No contexto constitucional brasileiro, "direitos civis" costuma ser
        # pesquisado junto dos direitos individuais e coletivos do Art. 5º.
        # Expande a busca sem transformar "civis" em "civil".
        if re.search(r"\bdireitos\s+civis\b", normalized_query):
            query_terms.extend(["individuais", "coletivos"])
        query_terms = list(dict.fromkeys(query_terms))
        if not query_terms or not contents:
            return [0.0] * len(contents)

        tokenized = [_tokens(content) for content in contents]
        document_count = len(tokenized)
        lengths = [len(tokens) for tokens in tokenized]
        average_length = (sum(lengths) / document_count) if document_count else 0.0
        if average_length == 0:
            return [0.0] * len(contents)

        term_counts = [Counter(tokens) for tokens in tokenized]
        document_frequency = {
            term: sum(1 for counts in term_counts if counts[term] > 0)
            for term in query_terms
        }
        idf = {
            term: math.log(1.0 + (document_count - df + 0.5) / (df + 0.5))
            for term, df in document_frequency.items()
        }

        query_phrase = original_query_terms
        k1, b = 1.5, 0.75
        scores: list[float] = []

        for tokens, counts, length in zip(tokenized, term_counts, lengths):
            matched_terms = [term for term in query_terms if counts[term] > 0]
            coverage = len(matched_terms) / len(query_terms)

            raw_bm25 = 0.0
            for term in query_terms:
                frequency = counts[term]
                if not frequency:
                    continue
                denominator = frequency + k1 * (1.0 - b + b * length / average_length)
                raw_bm25 += idf[term] * (frequency * (k1 + 1.0)) / denominator

            # Saturação independente do restante do corpus: não normaliza pelo
            # maior documento, o que fazia uma única palavra rara valer demais.
            bm25_component = raw_bm25 / (raw_bm25 + 1.0) if raw_bm25 > 0 else 0.0

            phrase_match = 0.0
            if len(query_phrase) > 1 and len(tokens) >= len(query_phrase):
                width = len(query_phrase)
                if any(tokens[i:i + width] == query_phrase
                       for i in range(len(tokens) - width + 1)):
                    phrase_match = 1.0

            scores.append(
                0.80 * coverage
                + 0.10 * bm25_component
                + 0.10 * phrase_match
            )

        return scores

    def search(self, query_embedding: list[float], k: int, min_score: float,
               query_text: str = "") -> list[Hit]:
        if k <= 0:
            return []
        with self._connect() as db:
            rows = db.execute("""
                SELECT d.filename, c.page, c.section, c.content, c.embedding
                FROM chunks c JOIN documents d ON d.id=c.document_id
            """).fetchall()

        if not rows:
            return []

        contents = [row[3] for row in rows]
        lexical_scores = self._lexical_scores(query_text, contents)
        candidates: list[Hit] = []

        for row, lexical_score in zip(rows, lexical_scores):
            filename, page, section, content, vector_json = row
            semantic_score = cosine(query_embedding, json.loads(vector_json))
            # A similaridade é mantida separada da pontuação lexical para diagnóstico.
            semantic_score = max(0.0, min(1.0, semantic_score))

            # Um trecho pode entrar pela semântica OU por uma correspondência lexical
            # forte. Isso evita perder correspondências exatas por um corte semântico.
            if semantic_score < min_score and lexical_score < 0.35:
                continue

            # Pesos iniciais conservadores: semântica continua predominante.
            combined_score = 0.70 * semantic_score + 0.30 * lexical_score
            candidates.append(Hit(
                filename=filename,
                page=page,
                text=content,
                score=combined_score,
                semantic_score=semantic_score,
                lexical_score=lexical_score,
                section=section,
            ))

        return sorted(candidates, key=lambda hit: hit.score, reverse=True)[:k]
