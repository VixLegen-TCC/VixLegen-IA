"""Seleção local de fontes sobre o índice SQLite V2/V3 (somente leitura)."""
from __future__ import annotations

from dataclasses import dataclass, replace, field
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
    options: list[dict] = field(default_factory=list)
    scope: str | None = None
    exact_inciso: bool = False
    complete: bool = False
    anchor: int | None = None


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


# A V3 achatou as quebras de linha; marcadores são heurísticos, não metadados.
_MARKER = re.compile(r'(?<!\w)([IVXLCDM]+)\s*[-–—]\s*(?=\S)')
_PARAGRAPH = re.compile(r'(?:^|[.;:\n]\s*)\s*(?:§\s*\d+(?:[º°ªo])?(?:[-–][A-Z])?|Parágrafo\s+único)\s*(?=\S)', re.I)
_PARAGRAPH_QUERY = re.compile(r'§\s*\d|\bpar[aá]grafo\s+(?:\d|[uú]nico)',re.I)


def roman(value):
    if not value.isdigit():
        return value.upper()
    n=int(value)
    if not 1<=n<=3999:
        return value
    out=''
    for amount,letter in [(1000,'M'),(900,'CM'),(500,'D'),(400,'CD'),(100,'C'),(90,'XC'),(50,'L'),(40,'XL'),(10,'X'),(9,'IX'),(5,'V'),(4,'IV'),(1,'I')]:
        count,n=divmod(n,amount); out+=letter*count
    return out


def _inciso_excerpt(group, value):
    """Seleciona apenas a primeira ocorrência textual anterior a parágrafos.

    Não funde páginas nem completa texto ausente. O fim pode estar fora do chunk.
    """
    target=roman(value)
    paragraph_seen=False
    for hit in group:
        # Remove o cabeçalho sintético somente para a detecção. O trecho devolvido
        # continua sendo um substring literal do texto indexado.
        text=hit.text
        header=ART.match(text.strip())
        offset=0
        if header:
            offset=len(text)-len(text.lstrip())+header.end()
        body=text[offset:]
        paragraph=_PARAGRAPH.search(body)
        end=paragraph.start() if paragraph else len(body)
        if not paragraph_seen:
            markers=[m for m in _MARKER.finditer(body,0,end)
                     if not re.search(r'\bincisos?\s*$',body[max(0,m.start()-20):m.start()],re.I)]
            for i,m in enumerate(markers):
                if m[1]!=target:
                    continue
                stop=markers[i+1].start() if i+1<len(markers) else end
                excerpt=body[m.start():stop].strip()
                if not excerpt:
                    continue
                # Um ponto final isolado não garante integridade; avisa se não
                # encontramos a fronteira do próximo dispositivo.
                complete=(i+1<len(markers) or paragraph is not None)
                return replace(hit,text=excerpt),complete
        if paragraph:
            paragraph_seen=True
    return None,False


def _registry_path(store):
    return Path(store.path).with_suffix('.normas_v42.json')


def _registry(store):
    path = _registry_path(store)
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data, dict):
        raise ValueError('Cadastro de normas inválido.')
    return data


def _readonly(store):
    return sqlite3.connect(Path(store.path).resolve().as_uri() + '?mode=ro', uri=True)


def register_adct(store, filename, start, end):
    """Limites físicos conferidos pelo usuário; vinculados ao hash do PDF."""
    if not (1 <= start <= end):
        raise ValueError('Informe páginas físicas positivas, início <= fim.')
    with _readonly(store) as db:
        row = db.execute('SELECT id,sha256 FROM documents WHERE filename=?',(filename,)).fetchone()
        if not row:
            raise ValueError('Arquivo não indexado. Use /docs.')
        pages = {r[0] for r in db.execute('SELECT DISTINCT page FROM chunks WHERE document_id=?',(row[0],))}
        if start not in pages or end not in pages:
            raise ValueError('Início e fim devem existir no índice. Confira as páginas físicas do PDF.')
    data = _registry(store)
    data[filename] = {'sha256':row[1], 'adct_inicio':start, 'adct_fim':end}
    path = _registry_path(store)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    tmp.replace(path)
    return data[filename]


def registered_scopes(store):
    data = _registry(store)
    if not data:
        return {}
    with _readonly(store) as db:
        hashes = dict(db.execute('SELECT filename,sha256 FROM documents'))
    return {name:v for name,v in data.items() if isinstance(v,dict) and hashes.get(name)==v.get('sha256')
            and isinstance(v.get('adct_inicio'),int) and isinstance(v.get('adct_fim'),int)
            and 1 <= v['adct_inicio'] <= v['adct_fim']}


def requested_scope(query):
    q=norm(query)
    if re.search(r'\b(?:adct|ato das disposicoes constitucionais transitorias)\b',q):
        return 'ADCT'
    if re.search(r'\b(?:corpo permanente|constituicao(?: federal)?|crfb|cf/88)\b',q):
        return 'CF'
    return None


def group_scope(group, registry):
    filename=group[0].filename
    config=registry.get(filename)
    if not config or any(h.page is None for h in group):
        return None
    lo,hi=config['adct_inicio'],config['adct_fim']
    if all(h.page < lo for h in group): return 'CF'
    if all(lo <= h.page <= hi for h in group): return 'ADCT'
    return 'fora_ou_misto'


def exact_article(store, query, vector, max_hits=6):
    ids = article_ids(query)
    if not ids:
        return None
    if len(ids) != 1:
        return Selection([], clarification='Para consultar os dispositivos com precisão, envie um artigo por pergunta.')
    target = ids[0]
    registry=registered_scopes(store)
    scope=requested_scope(query)
    with _readonly(store) as db:
        all_names = [r[0] for r in db.execute('SELECT filename FROM documents')]
        names = _filename_match(query, all_names)
        if scope=='ADCT' and not names:
            names=[n for n in all_names if n in registry or re.search(r'\b(?:adct|cf|constituicao)\b',norm(Path(n).stem).replace('_',' '))]
        if (_explicit_law(query) or scope or re.search(r'\.(?:pdf|docx|txt|md)\b',query,re.I)) and not names:
            return Selection([], clarification='Não identifiquei o arquivo da norma mencionada. Informe o nome do arquivo indexado (use /docs).')
        rows = db.execute("""SELECT d.filename,c.page,c.section,c.content,c.embedding,c.chunk_no
                             FROM chunks c JOIN documents d ON d.id=c.document_id
                             WHERE c.section IS NOT NULL ORDER BY d.filename,c.chunk_no""").fetchall()
    rows = [r for r in rows if section_id(r[2]) == target and (not names or r[0] in names)]
    if not rows:
        return Selection([], clarification=f'Não encontrei o Art. {target} identificado nos arquivos selecionados. Confira a norma e a indexação.')
    groups = []
    for row in rows:
        if not groups or row[0] != groups[-1][-1][0] or row[5] != groups[-1][-1][5]+1:
            groups.append([])
        groups[-1].append(row)
    qwords = words(query)
    def score(row):
        sem = max(0.0, cosine(vector, json.loads(row[4])))
        lex = len(qwords & words(row[3]))/max(1,len(qwords))
        return Candidate(row[0],row[1],row[2],row[3],sem,lex,.75*sem+.25*lex,row[5])
    ranked_groups = [[score(r) for r in g] for g in groups]
    # Escolha de ocorrência por identificador ou página, nunca por score sozinho.
    page_match = re.search(r'\b(?:pagina|pag\.?|p\.)\s*(\d+)\b', norm(query))
    anchor = re.search(r'\btrecho inicial\s+(\d+)\b',norm(query))
    if anchor:
        ranked_groups=[g for g in ranked_groups if g[0].order==int(anchor[1])]
    if page_match:
        ranked_groups=[g for g in ranked_groups if any(h.page == int(page_match[1]) for h in g)]
    if scope:
        ranked_groups=[g for g in ranked_groups if group_scope(g,registry) in (scope,None)]
        # Sem cadastro não afirmamos que uma ocorrência pertence ao ADCT.
        if scope=='ADCT' and ranked_groups and not (page_match or anchor):
            if any(group_scope(g,registry) is None for g in ranked_groups):
                return Selection([],clarification='Para identificar o ADCT com segurança, cadastre o intervalo de páginas físicas com /adct ou informe o arquivo e a página conferida.')
    else:
        ranked_groups=[g for g in ranked_groups if group_scope(g,registry)!='fora_ou_misto']
    if not ranked_groups:
        return Selection([], clarification='Não encontrei esse artigo na norma, ocorrência ou página indicada. Confira o cadastro e o PDF.')
    ranked_groups.sort(key=lambda g: (g[0].filename,g[0].order))
    if len(ranked_groups)>1:
        options=[]
        # Conserve a pergunta, inclusive intenção de explicação ou inciso.
        for g in ranked_groups[:8]:
            h=g[0]; kind=group_scope(g,registry)
            label=f'{h.filename} | '+(f'p. {h.page}–{g[-1].page}' if h.page is not None else f'trecho {h.order}')
            if kind in ('CF','ADCT'): label+=f' | {kind}'
            # O nome exato é acrescentado apenas se não estiver na pergunta.
            clean=re.sub(r'\btrecho inicial\s+\d+\b','',query,flags=re.I)
            clean=re.sub(r'\b(?:página|pagina|pag\.?|p\.)\s*\d+\b','',clean,flags=re.I)
            if norm(h.filename) not in norm(clean): clean+=f' de {h.filename}'
            choice=clean+f', trecho inicial {h.order}'
            if h.page is not None: choice+=f', página {h.page}'
            options.append({'label':label,'query':choice,'page':h.page})
        return Selection([],clarification='Encontrei ocorrências distintas. Escolha a opção que corresponde à norma desejada:',options=options)
    group = ranked_groups[0]
    confirmed_scope=group_scope(group,registry)
    note = 'Busca direta por artigo; a identificação depende da extração do documento.'
    if scope and confirmed_scope is None:
        note += ' Diploma não verificado por intervalo de páginas; confira a ocorrência no PDF.'
    inc = INC.search(query)
    if inc:
        if _PARAGRAPH_QUERY.search(query):
            return Selection([], clarification='A busca de inciso dentro de parágrafo ainda não está estruturada neste índice. Consulte o artigo e confira o parágrafo no documento.')
        match,complete=_inciso_excerpt(group,inc[1])
        if match is None:
            return Selection([], clarification='O artigo foi localizado, mas não identifiquei com segurança o marcador do inciso do caput. Confira a extração e o dispositivo.')
        selected=_budget([match],max_hits,max_chars=4200)
        note += ' Inciso do caput selecionado por marcador textual.'
        if not complete: note += ' O fim do inciso não foi confirmado; excerto possivelmente parcial.'
        return Selection(selected,note,scope=confirmed_scope,exact_inciso=True,complete=complete,anchor=group[0].order)
    selected = _budget(_dedupe(group),max_hits,max_chars=4200)
    if len(selected) < len(group): note += ' Seleção parcial; não é uma lista exaustiva.'
    return Selection(selected,note,scope=confirmed_scope,anchor=group[0].order)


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
    selected = _budget(_dedupe([h for h in items if h.score >= best-.075]), min(4,max(1,top_k)),max_chars=4200)
    return Selection(selected, 'Reranking local por relevância e remoção de duplicatas; não é uma garantia de pertinência jurídica.')
