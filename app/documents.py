"""Extrai texto e divide documentos em trechos, preservando artigos jurídicos."""
from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import re

from docx import Document
from pypdf import PdfReader

SUPPORTED = {".pdf", ".docx", ".txt", ".md"}

# Altere esta versão quando mudar a estratégia de divisão. O store usa isso
# para perceber que documentos antigos precisam ser reindexados.
CHUNKER_VERSION = "2"
WORDS_PER_CHUNK = 170
OVERLAP_WORDS = 25

# Reconhece cabeçalhos no começo de uma linha: Art. 5º, Artigo 5, Art. 1º-A etc.
_ARTICLE_START_RE = re.compile(
    r"(?im)^[ \t]*(?:Art(?:igo)?\.?)\s*(\d{1,3})"
    r"(?:\s*([º°ªo]))?(?:\s*[-–—]\s*([A-Z]))?(?=[ \t.:;–—-]|$)"
)


@dataclass(frozen=True)
class Chunk:
    text: str
    page: int | None = None
    section: str | None = None


def _normalize_page_text(text: str) -> str:
    """Limpa ruído sem apagar as quebras de linha usadas para achar artigos."""
    text = text.replace("\x00", "").replace("\x0c", "\n")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    # Junta palavras quebradas pelo fim de linha do PDF (ex.: constitucio-\nnal).
    text = re.sub(r"(?<=\w)-[ \t]*\n[ \t]*(?=\w)", "", text)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_pages(filename: str, content: bytes) -> list[tuple[int | None, str]]:
    extension = Path(filename).suffix.lower()
    if extension not in SUPPORTED:
        raise ValueError("Formato não aceito. Use PDF, DOCX, TXT ou MD.")

    if extension == ".pdf":
        try:
            reader = PdfReader(BytesIO(content))
            pages = [(n, _normalize_page_text(page.extract_text() or ""))
                     for n, page in enumerate(reader.pages, 1)]
        except Exception as exc:
            raise ValueError(
                "Não foi possível ler o PDF. Verifique se está protegido/corrompido."
            ) from exc
    elif extension == ".docx":
        try:
            doc = Document(BytesIO(content))
            lines = [p.text for p in doc.paragraphs]
            # Tabelas são frequentes em contratos e documentos jurídicos.
            for table in doc.tables:
                for row in table.rows:
                    lines.append(" | ".join(cell.text for cell in row.cells))
            pages = [(None, _normalize_page_text("\n".join(lines)))]
        except Exception as exc:
            raise ValueError("Não foi possível ler o DOCX.") from exc
    else:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError("Texto precisa estar codificado em UTF-8.") from exc
        pages = [(None, _normalize_page_text(text))]

    if not any(text.strip() for _, text in pages):
        raise ValueError("Documento sem texto extraível. PDF digitalizado exige OCR prévio.")
    return pages


def _split_words(text: str, words_per_chunk: int = WORDS_PER_CHUNK,
                 overlap: int = OVERLAP_WORDS) -> list[str]:
    """Divide um bloco sem atravessar o limite de seção/artigo recebido."""
    words = re.sub(r"\s+", " ", text).strip().split()
    if not words:
        return []
    if words_per_chunk <= 0 or overlap < 0 or overlap >= words_per_chunk:
        raise ValueError("Configuração inválida de tamanho/sobreposição dos trechos.")

    chunks: list[str] = []
    step = words_per_chunk - overlap
    for start in range(0, len(words), step):
        segment = words[start:start + words_per_chunk]
        if segment:
            chunks.append(" ".join(segment))
        if start + words_per_chunk >= len(words):
            break
    return chunks


def _article_section(match: re.Match[str]) -> str:
    number, ordinal, suffix = match.groups()
    marker = "º" if ordinal in {"º", "°", "ª", "o"} else ""
    article = f"Art. {number}{marker}"
    if suffix:
        article += f"-{suffix}"
    return article


def _split_page(page: int | None, text: str, inherited_section: str | None = None) -> list[Chunk]:
    """Separa por artigos primeiro; só divide em palavras dentro de cada artigo."""
    if not text.strip():
        return []

    matches = list(_ARTICLE_START_RE.finditer(text))
    if not matches:
        pieces = _split_words(text)
        if inherited_section:
            return [Chunk(f"{inherited_section}\n{piece}", page=page,
                          section=inherited_section) for piece in pieces]
        return [Chunk(piece, page=page) for piece in pieces]

    output: list[Chunk] = []

    # Texto anterior ao primeiro artigo (título, preâmbulo ou cabeçalho da página).
    prefix = text[:matches[0].start()].strip()
    prefix_chunks = _split_words(prefix)
    # Títulos curtos como "Dos direitos e deveres individuais e coletivos"
    # pertencem ao primeiro artigo da página e ajudam a recuperar o contexto.
    attach_prefix = bool(prefix_chunks) and len(prefix.split()) <= 60
    if prefix_chunks and not attach_prefix:
        for piece in prefix_chunks:
            output.append(Chunk(piece, page=page, section=None))

    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        article_text = text[match.start():end].strip()
        section = _article_section(match)
        body = text[match.end():end].strip()

        # O cabeçalho do artigo é repetido nos subtrechos para manter o contexto
        # quando um artigo longo precisa ser dividido em mais de uma parte.
        body_chunks = _split_words(body)
        if not body_chunks:
            body_chunks = [article_text]
        for piece_index, piece in enumerate(body_chunks):
            if piece == article_text:
                chunk_text = piece
            else:
                chunk_text = f"{section}\n{piece}".strip()
            if index == 0 and piece_index == 0 and attach_prefix:
                chunk_text = f"{prefix}\n{chunk_text}".strip()
            output.append(Chunk(chunk_text, page=page, section=section))

    return output


def to_chunks(filename: str, content: bytes) -> list[Chunk]:
    output: list[Chunk] = []
    current_section: str | None = None
    for page, text in extract_pages(filename, content):
        matches = list(_ARTICLE_START_RE.finditer(text))
        output.extend(_split_page(page, text, inherited_section=current_section))
        # Se o artigo continuar na página seguinte sem repetir o cabeçalho,
        # os trechos seguintes herdam a seção para não perder essa referência.
        if matches:
            current_section = _article_section(matches[-1])
    if not output:
        raise ValueError("Não foi possível gerar trechos a partir do documento.")
    return output
