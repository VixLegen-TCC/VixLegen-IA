"""Seleção local de fontes sobre o índice SQLite V2/V3 (somente leitura)."""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
import sqlite3
import unicodedata


def norm(s: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFKD', s.casefold())
                   if not unicodedata.combining(c))


# Ordinais precisam ser reconhecidos antes de NFKD transformar º em o.
ART = re.compile(r'\b(?:art(?:igo)?s?\.?)[ \t]*(\d{1,5})(?:[º°ªo])?'
                 r'(?:\s*[-–]\s*([a-z]))?(?!\w)', re.I)
INC = re.compile(r'\binciso\s+([IVXLCDM]+|\d+)\b', re.I)


def article_ids(text: str) -> list[str]:
    return list(dict.fromkeys(str(int(m[1])) + ('-' + m[2].upper() if m[2] else '')
                              for m in ART.finditer(text)))


def section_id(section: str | None) -> str | None:
    m = ART.fullmatch((section or '').strip())
    return str(int(m[1])) + ('-' + m[2].upper() if m[2] else '') if m else None


def words(s: str) -> set[str]:
    stop = set('a o as os de da do das dos e em no na nos nas um uma que qual quais como para por com sobre sao esta estao previsto previstos prevista previstas artigo art constituicao federal'.split())
    return set(re.findall(r'[a-z0-9]+', norm(s))) - stop


def cosine(a, b):
    if len(a) != len(b):
        raise ValueError('Dimensões de embeddings diferentes. Confira o modelo do índice.')
    den = math.sqrt(sum(x*x for x in a)*sum(x*x for x in b))
    return sum(x*y for x,y in zip(a,b))/den if den else 0.0


@dataclass(frozen=True)
class Candidate:
    filename: str
    page: int | None
    section: str | None
    text: str
    semantic_score: float
    lexical_score: float
    score: float
    order: int = 0


@dataclass
class Selection:
    hits: list[Candidate]
    note: str = ''
    clarification: str = ''


def _filename_match(query: str, names: list[str]) -> list[str]:
    q = norm(query)
    # Primeiro, nome exato do arquivo ou radical suficientemente distintivo.
    direct = [n for n in names if norm(n) in q or
              (len(Path(n).stem) >= 4 and re.search(r'\b'+re.escape(norm(Path(n).stem))+r'\b', q))]
    if direct:
        return direct
    aliases = [
        (r'\b(?:constituicao(?: federal)?|cf(?:/88)?|crfb)\b', r'\b(?:cf|cf88|crfb|constituicao)\b'),
        (r'\b(?:codigo civil|cc)\b', r'\b(?:cc|codigo civil)\b'),
        (r'\b(?:codigo penal|cp)\b', r'\b(?:cp|codigo penal)\b'),
        (r'\b(?:codigo de processo civil|cpc)\b', r'\b(?:cpc|codigo de processo civil)\b'),
        (r'\b(?:codigo de processo penal|cpp)\b', r'\b(?:cpp|codigo de processo penal)\b'),
        (r'\b(?:clt|consolidacao das leis do trabalho)\b', r'\b(?:clt|consolidacao das leis do trabalho)\b'),
    ]
    def cleaned(n):
        return re.sub(r'[_-]+', ' ', norm(Path(n).stem))
    matched = {n for qpat, npat in aliases if re.search(qpat, q)
               for n in names if re.search(npat, cleaned(n))}
    return sorted(matched)


def _explicit_law(query: str) -> bool:
    return bool(re.search(r'\b(?:constituicao|cf|crfb|codigo civil|codigo penal|codigo de processo (?:civil|penal)|cpc|cpp|clt|cc|cp)\b', norm(query)))


def _dedupe(items):
    out = []
    for hit in items:
        if any(hit.filename == h.filename and hit.page == h.page and hit.section == h.section
               and (hit.text == h.text or (len(words(hit.text) | words(h.text)) > 0 and
                   len(words(hit.text) & words(h.text))/len(words(hit.text) | words(h.text)) >= .9)) for h in out):
            continue
        out.append(hit)
    return out


def _budget(items, max_hits, max_chars=6200):
    out, used = [], 0
    for h in items:
        cost = len(h.text) + len(h.filename) + 100
        if len(out) >= max_hits or used + cost > max_chars:
            continue
        out.append(h)
        used += cost
    return out


def _inciso_match(text: str, inciso: str) -> bool:
    # Heurística: o índice antigo não armazena limites de incisos.
    return bool(re.search(r'(?:^|\s)'+re.escape(inciso)+r'\s*[-–—]', text, re.I))


def exact_article(store, query, vector, max_hits=6):
    """Procura o artigo em todo o banco, sem depender do top-k semântico."""
    ids = article_ids(query)
    if not ids:
        return None
    if len(ids) != 1:
        return Selection([], clarification='Para consultar os dispositivos com precisão, envie um artigo por pergunta.')
    target = ids[0]
    # URI read-only: não cria nem altera o banco.
    uri = Path(store.path).resolve().as_uri() + '?mode=ro'
    with sqlite3.connect(uri, uri=True) as db:
        all_names = [r[0] for r in db.execute('SELECT filename FROM documents')]
        names = _filename_match(query, all_names)
        if _explicit_law(query) and not names:
            return Selection([], clarification='Não identifiquei o arquivo da norma mencionada. Informe o nome do arquivo indexado (use /docs).')
        rows = db.execute('''SELECT d.filename,c.page,c.section,c.content,c.embedding,c.chunk_no
                             FROM chunks c JOIN documents d ON d.id=c.document_id
                             WHERE c.section IS NOT NULL ORDER BY d.filename,c.chunk_no''').fetchall()
    rows = [r for r in rows if section_id(r[2]) == target and (not names or r[0] in names)]
    if not rows:
        return Selection([], clarification=f'Não encontrei o Art. {target} identificado nos arquivos selecionados. Confira a norma e a indexação.')
    groups = []
    for row in rows:
        if not groups or row[0] != groups[-1][-1][0] or row[5] != groups[-1][-1][5]+1:
            groups.append([])
        groups[-1].append(row)
    # Grupos são ocorrências contíguas: evita misturar CF, ADCT ou leis distintas.
    files = {g[0][0] for g in groups}
    if len(files) > 1:
        return Selection([], clarification='Esse artigo aparece em mais de um arquivo: '+', '.join(sorted(files))+'. Informe a norma ou o nome do arquivo.')
    qwords = words(query)
    def score(row):
        sem = max(0.0, cosine(vector, json.loads(row[4])))
        lex = len(qwords & words(row[3]))/max(1,len(qwords))
        return Candidate(row[0],row[1],row[2],row[3],sem,lex,.75*sem+.25*lex,row[5])
    ranked_groups = [[score(r) for r in g] for g in groups]
    ranked_groups.sort(key=lambda g: max(h.score for h in g), reverse=True)
    # Permite escolher uma ocorrência por página física do PDF.
    page_match = re.search(r'\b(?:pagina|pag\.?|p\.)\s*(\d+)\b', norm(query))
    if page_match:
        page = int(page_match[1]); ranked_groups = [g for g in ranked_groups if any(h.page == page for h in g)]
        if not ranked_groups:
            return Selection([], clarification='Não encontrei esse artigo na página indicada.')
    if len(ranked_groups) > 1:
        first, second = ranked_groups[:2]
        gap = max(h.score for h in first)-max(h.score for h in second)
        # Não une ocorrências separadas; quando a diferença é pequena, pede confirmação.
        if gap < .10:
            labels = '; '.join(f'p. {g[0].page}–{g[-1].page}' if g[0].page is not None else f'trechos {g[0].order}–{g[-1].order}' for g in ranked_groups[:5])
            return Selection([], clarification=f'Encontrei ocorrências diferentes do Art. {target} em {labels}. Informe a página do PDF ou use um arquivo separado para a norma.')
    group = ranked_groups[0]
    inc = INC.search(query)
    note = 'Busca direta pelo número do artigo; numeração e seção dependem da extração do PDF.'
    if len(ranked_groups) > 1:
        note += ' Há outras ocorrências; foi escolhida a de maior relevância, sem misturá-las.'
    if inc:
        matches = [h for h in group if _inciso_match(h.text, inc[1].upper())]
        if not matches:
            return Selection([], clarification='O artigo foi localizado, mas não identifiquei o marcador do inciso solicitado nos trechos. Confira a grafia ou a extração.')
        orders = {h.order for h in matches}
        near = [h for h in group if h.order in orders or h.order-1 in orders]
        selected = _budget(_dedupe(near), max_hits)
        note += ' Inciso localizado por marcador textual; a seleção pode incluir incisos vizinhos.'
    else:
        # Caput primeiro e depois os demais trechos em ordem documental.
        selected = _budget(_dedupe(group), max_hits)
    if len(selected) < len(group):
        note += ' Foram selecionados apenas alguns trechos; não apresente a resposta como lista exaustiva.'
    return Selection(selected, note)


def retrieve(store, query, vector, top_k, min_score):
    explicit = exact_article(store, query, vector, max_hits=min(6,max(4,top_k))) if article_ids(query) else None
    if explicit is not None:
        return explicit
    raw = store.search(vector, k=max(24,top_k*6), min_score=min_score, query_text=query)
    if not raw:
        return Selection([])
    items = [Candidate(h.filename,h.page,h.section,h.text,h.semantic_score,h.lexical_score,h.score) for h in raw]
    # Reranking determinístico: dá maior peso ao sinal semântico, limita ruído de
    # correspondência lexical e remove resultados próximos/duplicados.
    items = [Candidate(h.filename,h.page,h.section,h.text,h.semantic_score,h.lexical_score,
                       .82*h.semantic_score+.18*h.lexical_score) for h in items]
    items.sort(key=lambda h:h.score, reverse=True)
    best = items[0].score
    selected = _budget(_dedupe([h for h in items if h.score >= best-.075]), min(4,max(1,top_k)))
    return Selection(selected, 'Reranking local por relevância e remoção de duplicatas; não é uma garantia de pertinência jurídica.')
