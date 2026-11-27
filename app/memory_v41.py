"""Memória explícita da sessão; nenhuma variável global por usuário."""
from __future__ import annotations
import re
from .retrieval_v41 import article_ids, section_id, INC, norm, _explicit_law

_FILE = re.compile(r'\.(?:pdf|docx|txt|md)\b', re.I)
# Reconhece apenas continuidades claras. Não herda assunto para perguntas novas.
_SHORT_INC = re.compile(r'^(?:e\s+)?(?:(?:o\s+que\s+(?:diz|estabelece|prev[eê]|significa)|explique|detalhe)\s+)?(?:o\s+)?inciso\s+([ivxlcdm]+|\d+)(?:\s*,?\s+o\s+que\s+(?:diz|significa))?\s*[?.!]*$', re.I)
_SHORT_ART = re.compile(r'^(?:e\s+)?(?:o\s+)?(?:art(?:igo)?\.?)[ \t]*\d+(?:[º°ªo])?(?:\s*[-–]\s*[a-z])?\s*[?.!]*$', re.I)
_ELABORATE = re.compile(r'^(?:(?:e\s+)?(?:pode\s+)?(?:me\s+)?(?:explicar|explique|detalhar|detalhe|aprofundar|aprofunde|resumir|resuma)(?:\s+(?:melhor|mais|isso|esse\s+inciso|esse\s+artigo|essa\s+parte))?|(?:me\s+)?(?:d[eê]|da|dar|mostre|mostra|pode\s+dar)\s+(?:um\s+)?exemplos?|(?:um\s+)?exemplo|o\s+que\s+(?:isso\s+)?significa(?:\s+isso)?|como\s+(?:isso\s+)?funciona(?:\s+na\s+pr[aá]tica)?)\s*[?.!]*$', re.I)


def safe_reference(value):
    if not isinstance(value, dict):
        return None
    article = value.get('artigo')
    filename = value.get('arquivo')
    page = value.get('pagina')
    inciso = value.get('inciso')
    if not isinstance(article,str) or not re.fullmatch(r'\d{1,5}(?:-[A-Z])?', article):
        return None
    if not isinstance(filename,str) or not filename.strip() or len(filename)>240 or '\n' in filename or '\r' in filename:
        return None
    if not isinstance(page,int) or isinstance(page,bool) or page<1:
        page=None
    if not isinstance(inciso,str) or not re.fullmatch(r'[IVXLCDM]+|\d+',inciso):
        inciso=None
    return {'artigo':article,'arquivo':filename,'pagina':page,'inciso':inciso}


def last_reference(history):
    # Não atravessa uma mudança de assunto nem recupera referências de outros usuários.
    if not history or history[-1].get('tipo') != 'juridico':
        return None
    return safe_reference(history[-1].get('referencia'))


def reference_from_sources(query, sources):
    ids=article_ids(query)
    if len(ids)!=1 or not sources:
        return None
    matching=[s for s in sources if section_id(s.get('secao'))==ids[0]]
    if not matching or len(matching)!=len(sources) or len({s['arquivo'] for s in matching})!=1:
        return None
    inc=INC.search(query)
    return safe_reference({'artigo':ids[0], 'arquivo':matching[0]['arquivo'],
                           'pagina':matching[0].get('pagina'), 'inciso':inc[1].upper() if inc else None})


def build_query(ref, *, artigo=None, inciso=None, same_article=True, instruction=''):
    article=artigo or ref['artigo']
    # Nome do arquivo exato reduz ambiguidades entre diplomas.
    query=f'Artigo {article} de {ref["arquivo"]}'
    if inciso:
        query+=f', inciso {inciso}'
    if same_article and ref.get('pagina'):
        query+=f', página {ref["pagina"]}'
    if instruction:
        query=f'{instruction}: {query}'
    return query


def resolve(question, history):
    """Retorna (consulta, esclarecimento) ou None para o roteador usual."""
    ref=last_reference(history)
    short_inc=_SHORT_INC.fullmatch(question.strip())
    short_art=_SHORT_ART.fullmatch(question.strip())
    if short_inc:
        if not ref:
            return ('', 'De qual artigo e norma é esse inciso? Ex.: inciso II do artigo 5º da Constituição Federal.')
        return (build_query(ref,inciso=short_inc[1].upper(),instruction='O que estabelece'), '')
    if short_art and ref:
        target=article_ids(question)[0]
        return (build_query(ref,artigo=target,same_article=target==ref['artigo'],instruction='Explique'), '')
    if _ELABORATE.fullmatch(question.strip()) and ref:
        return (build_query(ref,inciso=ref.get('inciso'),instruction=question.rstrip('?.!')), '')
    # Não aceita uma reformulação que deixe o inciso sem artigo. Se a pergunta
    # nomeia outro diploma, não herda o artigo do anterior automaticamente.
    return None


def needs_article(question):
    return bool(INC.search(question) and not article_ids(question) and
                (_SHORT_INC.fullmatch(question.strip()) or _explicit_law(question) or _FILE.search(question)))
