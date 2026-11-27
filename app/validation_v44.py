"""Validação conservadora de respostas estruturadas. Não prova implicação jurídica."""
from __future__ import annotations
import json,re,unicodedata
from collections import Counter
from .retrieval_v42 import norm

STOP=set('a o as os um uma uns umas de da do das dos em no na nos nas e ou que se para por com ao aos sua seu suas seus este esta esse essa isso ser sao foi como conforme segundo artigo inciso paragrafo fonte texto dispositivo regra direito direitos lei legal constituicao federal estabelece previsto prevista previstos brasileiras brasileiros brasil pessoa pessoas hipotetico hipotetica imagine exemplo'.split())

def normalized(text):
    return ' '.join(text.split())

def terms(text):
    return {w.rstrip('s') for w in re.findall(r'[a-z]{3,}',norm(text)) if w not in STOP}

def non_latin(text):
    # Detecta a falha observada (chinês), além de outros alfabetos. Não é detector completo de idioma.
    return any(c.isalpha() and c not in 'ºª' and 'LATIN' not in unicodedata.name(c,'') for c in text)

def matching_refs(text, source):
    from .retrieval_v42 import article_ids, roman
    q = norm(text)
    articles = article_ids(text)
    if any(a != source.get('artigo') for a in articles): return False
    if re.search(r'\barts?\.?\s*\d', q) and not articles: return False
    for m in re.finditer(r'\binciso\s+([ivxlcdm]+|\d+)\b', q):
        if roman(m[1]) != source.get('inciso'): return False
    for m in re.finditer(r'(?:§\s*|\bparagrafo\s+)(\d+)(?:[º°ªo])?(?:\s*[-–]\s*([a-z]))?', q):
        if str(int(m[1]))+('-'+m[2].upper() if m[2] else '') != source.get('paragrafo'): return False
    for m in re.finditer(r'\balinea\s+([a-z])\b', q):
        if m[1] != source.get('alinea'): return False
    return True


def validate_payload(raw,sources,reason,example=False,*,check_raw_script=True,allow_matching_refs=False, flexible_example=False, advisory_anchor=False):
    errors=[]; accepted=[]
    if reason=='length':errors.append('limite de geração')
    if check_raw_script and non_latin(raw):errors.append('caracteres de alfabeto não latino')
    try: obj=json.loads(raw)
    except (ValueError,TypeError):return [], errors+['JSON inválido']
    items=obj.get('itens') if isinstance(obj,dict) else None
    if not isinstance(items,list) or not 1<=len(items)<=5:return [],errors+['estrutura de itens inválida']
    by_id={s['id']:s for s in sources}
    used=set()
    for item in items:
        if not isinstance(item,dict):errors.append('item inválido');continue
        sid=item.get('fonte'); quote=item.get('evidencia'); claim=item.get('explicacao'); ex=item.get('exemplo','')
        if type(sid) is not int or sid not in by_id:errors.append('ID de fonte inexistente');continue
        if sid in used:errors.append('fonte repetida');continue
        used.add(sid); s=by_id[sid]; evidence=s['trecho']
        if not isinstance(quote,str) or len(quote.strip())<12 or normalized(quote) not in normalized(evidence):errors.append('evidência literal ausente na fonte indicada');continue
        if not isinstance(claim,str) or not claim.strip() or len(claim)>1600 or not isinstance(ex,str) or len(ex)>1200:errors.append('explicação ou exemplo inválido');continue
        if example and not ex.strip():errors.append('exemplo hipotético ausente');continue
        if not example and ex.strip():errors.append('exemplo não solicitado');continue
        combined=claim+' '+ex
        if non_latin(combined):errors.append('caracteres de alfabeto não latino')
        if re.search(r'\[\s*\d|\[\s*fonte',combined,re.I):errors.append('citação manual na explicação')
        # Evita que o Qwen renumere os dispositivos: a referência vem do Python.
        ref_pattern=r'\b(?:art(?:igo)?s?\.?\s*\d|inciso\s+(?:[ivxlcdm]+|\d+)\b|par[aá]grafo\s+\d|al[ií]nea\s+[a-z]\b)|§\s*\d'
        if re.search(ref_pattern,combined,re.I):
            if not allow_matching_refs or not matching_refs(combined,s):
                errors.append('numeração de dispositivo gerada pelo modelo')
        if re.search(r'\b(?:decreto[- ]lei|lei|emenda constitucional)\s*(?:n[.º°o]*\s*)?\d|\badicional ao decreto',norm(combined)):errors.append('norma numerada ou denominação não autorizada')
        if any(normalized(q) not in normalized(evidence) for q in re.findall(r'["“]([^"”\n]{5,})["”]',combined)):errors.append('aspas sem texto correspondente')
        # Heurística lexical por fonte: rejeita explicações sem qualquer ligação textual.
        # Não verifica negações, exceções, validade temporal ou inferências jurídicas.
        qwords=terms(claim); ewords=terms(evidence)
        weak_anchor = not (qwords & ewords) or (len(qwords)>=8 and len(qwords & ewords)/len(qwords)<.10)
        # Exemplos admitem paráfrases e vocabulário novo; similaridade lexical
        # é diagnóstico, nunca prova de que uma interpretação é correta.
        if not (example and flexible_example) and not advisory_anchor:
            if qwords and not qwords & ewords:errors.append('explicação sem âncora lexical na fonte indicada')
            # Proporção baixa não implica erro: textos mais detalhados usam termos novos.
        if example and re.search(r'\b(?:e ilegal|e crime|sera condenado|deve ser preso|tem direito a indenizacao|automaticamente ilegal|sempre ilegal|garante indenizacao)\b',norm(combined)):errors.append('conclusão categórica em exemplo hipotético')
        ws=norm(combined).split(); grams=Counter(tuple(ws[i:i+5]) for i in range(max(0,len(ws)-4)))
        if any(n>=3 for n in grams.values()):errors.append('repetição excessiva')
        accepted.append({'fonte_id':sid,'evidencia':quote.strip(),'explicacao':claim.strip(),'exemplo':ex.strip(),'ancora_lexical_fraca':weak_anchor})
    if example and not any(x['exemplo'] for x in accepted):errors.append('exemplo hipotético ausente')
    if not accepted:errors.append('nenhum item aproveitável')
    if sum(len(x['explicacao'].split())+len(x['exemplo'].split()) for x in accepted)>420:errors.append('excesso de extensão')
    return (accepted if not errors else []),list(dict.fromkeys(errors))

def render(items):
    return '\n\n'.join(x['explicacao']+f" [{x['fonte_id']}]"+('\nExemplo hipotético: '+x['exemplo'] if x['exemplo'] else '') for x in items)


# Formato reduzido: Python associa o texto da fonte, em vez de pedir ao modelo
# uma cópia literal redundante. O excerto é contexto, não prova de implicação.
def response_schema(sources, example=False):
    fields = {'explicacao': {'type': 'string'}, 'exemplo': {'type': 'string'}}
    if not example:
        fields['exemplo']['enum'] = ['']
    if len(sources) == 1:
        return {'type': 'object', 'properties': fields,
                'required': list(fields), 'additionalProperties': False}
    fields = {'fonte': {'type': 'integer', 'enum': [s['id'] for s in sources]}, **fields}
    item = {'type': 'object', 'properties': fields, 'required': list(fields), 'additionalProperties': False}
    return {'type': 'object', 'properties': {'itens': {'type': 'array', 'items': item,
            'minItems': 1, 'maxItems': min(5, len(sources))}},
            'required': ['itens'], 'additionalProperties': False}


def validate_compact(raw, sources, reason, example=False, *, advisory_anchor=False):
    if reason == 'length':
        return [], ['limite de geração']
    if non_latin(raw):
        return [], ['caracteres de alfabeto não latino']
    try:
        obj = json.loads(raw)
    except (ValueError, TypeError):
        return [], ['JSON inválido']
    if not isinstance(obj, dict):
        return [], ['objeto JSON esperado']
    if len(sources) == 1:
        if set(obj) != {'explicacao', 'exemplo'}:
            return [], ['esperados somente os campos explicacao e exemplo']
        items = [{'fonte': sources[0]['id'], **obj}]
    else:
        items = obj.get('itens')
        if set(obj) != {'itens'} or not isinstance(items, list) or not 1 <= len(items) <= min(5, len(sources)):
            return [], ['estrutura de itens inválida']
    by_id = {s['id']: s for s in sources}
    expanded = []
    for item in items:
        if not isinstance(item, dict) or set(item) != {'fonte', 'explicacao', 'exemplo'}:
            return [], ['campos do item inválidos']
        sid = item['fonte']
        if type(sid) is not int or sid not in by_id:
            return [], ['ID de fonte inexistente']
        expanded.append({**item, 'evidencia': by_id[sid]['trecho']})
    claims, errors = validate_payload(json.dumps({'itens': expanded}, ensure_ascii=False), sources, reason, example, check_raw_script=False, allow_matching_refs=True, flexible_example=True, advisory_anchor=advisory_anchor and len(sources)==1)
    for claim in claims:
        claim['evidencia_origem'] = 'excerto_associado_pelo_python'
    return claims, errors
