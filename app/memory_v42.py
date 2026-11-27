"""Memória explícita da sessão; nenhuma variável global por usuário."""
from __future__ import annotations
import re
from .retrieval_v42 import article_ids, section_id, INC, norm, _explicit_law, roman

_FILE = re.compile(r'\.(?:pdf|docx|txt|md)\b', re.I)
# Reconhece apenas continuidades claras. Não herda assunto para perguntas novas.
_SHORT_INC = re.compile(r'^(?:e\s+)?(?:(?:o\s+que\s+(?:diz|estabelece|prev[eê]|significa)|explique|detalhe|transcreva|mostre|copie)\s+)?(?:o\s+)?inciso\s+([ivxlcdm]+|\d+)(?:\s*,?\s+o\s+que\s+(?:diz|significa))?\s*[?.!]*$', re.I)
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
    result={'artigo':article,'arquivo':filename,'pagina':page,'inciso':inciso}
    if value.get('diploma') in ('CF','ADCT'): result['diploma']=value['diploma']
    anchor=value.get('ocorrencia')
    if isinstance(anchor,int) and not isinstance(anchor,bool) and anchor>=0: result['ocorrencia']=anchor
    return result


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
                           'pagina':matching[0].get('pagina'), 'inciso':roman(inc[1]) if inc else None,
                           'diploma':matching[0].get('diploma'),'ocorrencia':matching[0].get('ocorrencia')})


def build_query(ref, *, artigo=None, inciso=None, same_article=True, instruction=''):
    article=artigo or ref['artigo']
    # Nome do arquivo exato reduz ambiguidades entre diplomas.
    query=f'Artigo {article} de {ref["arquivo"]}'
    if ref.get('diploma')=='CF': query+=', corpo permanente da Constituição Federal'
    elif ref.get('diploma')=='ADCT': query+=', ADCT'
    if inciso:
        query+=f', inciso {inciso}'
    if same_article and ref.get('ocorrencia') is not None:
        query+=f', trecho inicial {ref["ocorrencia"]}'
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


def safe_pending(value):
    if not isinstance(value,dict): return None
    opts=value.get('opcoes')
    if not isinstance(opts,list): return None
    clean=[]
    for opt in opts[:8]:
        if not isinstance(opt,dict): continue
        label,query=opt.get('label'),opt.get('query')
        if not isinstance(label,str) or not isinstance(query,str) or not label.strip() or not query.strip(): continue
        page=opt.get('page')
        clean.append({'label':label[:300],'query':query[:1600],'page':page if isinstance(page,int) and not isinstance(page,bool) else None})
    return {'opcoes':clean} if clean else None


def last_pending(history):
    if not history or history[-1].get('tipo')!='juridico': return None
    return safe_pending(history[-1].get('pendencia'))


def pending_choice(question,history):
    """None = assunto novo; (consulta, pendência) = escolha ou pedido de escolha."""
    pending=last_pending(history)
    if not pending: return None
    opts=pending['opcoes']
    q=norm(question).strip(' ?!.')
    if q in ('sim','isso','correto','exatamente','esse mesmo','essa mesmo'):
        return (opts[0]['query'],None) if len(opts)==1 else ('',pending)
    if q in ('nao','nenhum','nenhuma','cancelar'):
        return ('',None)
    m=re.fullmatch(r'(?:opcao\s+|a\s+|o\s+)?(\d+)(?:a|o)?',q)
    ordinals={'primeira':1,'primeiro':1,'segunda':2,'segundo':2,'terceira':3,'terceiro':3,'quarta':4,'quarto':4}
    n=int(m[1]) if m else ordinals.get(re.sub(r'^[ao]\s+','',q))
    if n is not None:
        return (opts[n-1]['query'],None) if 1<=n<=len(opts) else ('',pending)
    m=re.fullmatch(r'(?:pagina|pag\.?|p\.)\s*(\d+)',q)
    if m:
        matches=[o for o in opts if o.get('page')==int(m[1])]
        return (matches[0]['query'],None) if len(matches)==1 else ('',pending)
    return None


def format_options(pending):
    return '\n'.join(f'{i}. {o["label"]}' for i,o in enumerate(pending['opcoes'],1))
