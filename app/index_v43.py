"""Índice independente V4.3; texto extraído e hierarquia, sem alterar a V4.2."""
from __future__ import annotations
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import hashlib, json, re, sqlite3, unicodedata
from collections import defaultdict
from pypdf import PdfReader
from .retrieval_v42 import norm, cosine, words, roman

# Perfil exclusivamente da edição fornecida, identificado pelo conteúdo, não pelo nome.
CF_SHA = '324b3e19c1ead8f284249331324a973a2ff4c0205509585bdcaa5269f9039298'
VERSION = '4.3.1'
ART = re.compile(r'^Art(?:igo)?\.?\s*(\d+)(?:[º°ª])?(?:\s*[-–]\s*([A-Z]))?\.?\s+(?=\S)(.*)$',re.I)
HEADER = re.compile(r'^(?:ADCT\s*[–—-]\s*)?Art\.\s*\d+(?:[º°ª])?(?:\s*[-–]\s*[A-Z])?\s*,\s*.+$',re.I)
PAR = re.compile(r'^(?:§\s*(\d+)(?:[º°ª])?(?:\s*[-–]\s*([A-Z]))?|Parágrafo\s+único)\.?\s*(.*)$',re.I)
INC = re.compile(r'^([IVXLCDM]+(?: +[IVXLCDM]+)*)\s*[–—-]\s*(.+)$')
ALI = re.compile(r'^([a-z])\)\s*(.+)$')
TITLE = re.compile(r'^(?:TÍTULO|CAPÍTULO|SEÇÃO|SUBSEÇÃO)\s+[IVXLCDM]+(?:-[A-Z])?(?:\s*[–—-].*)?$',re.I)
ADCT = 'ato das disposicoes constitucionais transitorias'
NAMES={'CF':'Constituição Federal — corpo permanente','ADCT':'Ato das Disposições Constitucionais Transitórias'}

@dataclass
class Unit:
    diploma: str | None
    artigo: str | None
    ocorrencia: int
    paragrafo: str | None
    inciso: str | None
    alinea: str | None
    tipo: str
    pagina: int | None
    pagina_fim: int | None
    texto: str
    titulo: str = ''
    capitulo: str = ''


def extract_pages(filename, content):
    ext=Path(filename).suffix.lower()
    if ext=='.pdf':
        return [(i,p.extract_text() or '') for i,p in enumerate(PdfReader(BytesIO(content)).pages,1)]
    if ext=='.docx':
        from docx import Document
        doc=Document(BytesIO(content)); lines=[p.text for p in doc.paragraphs]
        lines.extend(' | '.join(c.text for c in r.cells) for t in doc.tables for r in t.rows)
        return [(None,'\n'.join(lines))]
    if ext in ('.txt','.md'):
        return [(None,content.decode('utf-8-sig'))]
    raise ValueError('Use PDF, DOCX, TXT ou MD.')


def cleaned_lines(text, page, verified=False):
    lines=[re.sub(r'[^\S\n]+',' ',s.replace('\u00ad','').replace('\x00','')).strip() for s in text.splitlines()]
    lines=[s for s in lines if s]
    if verified:
        if lines and lines[0].isdigit() and int(lines[0])==page-1: lines.pop(0)
        if lines and HEADER.fullmatch(lines[0]): lines.pop(0)
        if lines and norm(lines[-1])=='sumario': lines.pop()
    else:
        # Somente cabeçalho inequívoco, não remove a primeira linha de artigo real.
        if lines and HEADER.fullmatch(lines[0]): lines.pop(0)
        if lines and norm(lines[-1])=='sumario': lines.pop()
    return lines


def join_lines(lines):
    # O PDF usa espaço + hífen para algumas quebras de composição. Não modifica
    # hifens internos; união de linha é normalização, não transcrição diplomática.
    out=''
    for line in lines:
        if out.endswith(' -') and line and line[0].islower(): out=out[:-2]+line
        elif out.endswith('-') and line and line[0].islower(): out+=line
        else: out+=((' ' if out else '')+line)
    return out.strip()


def parse_pages(pages, verified=False):
    units=[]; current=None; buf=[]; scope='CF' if verified else None
    article=None; anchor=0; paragraph=None; inciso=None; alinea=None
    title=''; chapter=''; heading=None; stopped=False
    def flush():
        nonlocal current,buf
        if current and buf:
            current.texto=join_lines(buf)
            if current.texto: units.append(current)
        current=None; buf=[]
    def start(kind,line,page):
        nonlocal current,buf
        flush(); current=Unit(scope,article,anchor,paragraph,inciso,alinea,kind,page,page,'',title,chapter); buf=[line]
    for page,raw in pages:
        if verified and not (page==10 or 12<=page<=208 or 214<=page<=279): continue
        if verified and page==214:
            flush(); scope='ADCT'; article=None; paragraph=inciso=alinea=None; title=chapter=''; stopped=False
        if current and current.tipo=='texto' and current.pagina_fim!=page: flush()
        for line in cleaned_lines(raw,page,verified):
            n=norm(line)
            if verified and re.match(r'^brasilia,\s*5 de outubro de 1988',n):
                flush(); stopped=True; break
            if stopped: continue
            if n==ADCT:
                flush(); scope='ADCT'; article=None; paragraph=inciso=alinea=None; title=chapter=''; heading=None; continue
            if TITLE.fullmatch(line):
                flush(); heading=line
                if norm(line).startswith('titulo'): title=line; chapter=''
                elif norm(line).startswith('capitulo'): chapter=line
                continue
            if heading and not (ART.match(line) or PAR.match(line) or INC.match(line) or ALI.match(line)):
                if norm(heading).startswith('titulo'): title=heading+' — '+line
                elif norm(heading).startswith('capitulo'): chapter=heading+' — '+line
                heading=None; continue
            heading=None
            m=ART.match(line)
            # Cabeçalho editorial com vírgula não é artigo.
            if m and line.startswith(('Art','ART')) and not HEADER.fullmatch(line):
                flush(); article=str(int(m[1]))+('-'+m[2].upper() if m[2] else ''); anchor+=1
                paragraph=inciso=alinea=None; start('caput',line,page); continue
            m=PAR.match(line)
            if article and m:
                paragraph=(str(int(m[1]))+('-'+m[2].upper() if m[2] else '')) if m[1] else 'unico'; inciso=alinea=None
                start('paragrafo',line,page); continue
            m=INC.match(line)
            if article and m:
                inciso=m[1].replace(' ',''); alinea=None; start('inciso',inciso+line[m.end(1):],page); continue
            m=ALI.match(line)
            if article and m:
                alinea=m[1]; start('alinea',line,page); continue
            if current is None:
                if article: # título intermediário não deve herdar o artigo anterior
                    continue
                start('texto',line,page)
            else:
                buf.append(line); current.pagina_fim=page
    flush()
    out=[]
    for u in units:
        if u.tipo=='texto' and len(u.texto.split())>180:
            from dataclasses import replace
            out.extend(replace(u,texto=t) for t in split_text(u.texto))
        else:out.append(u)
    return out


def parse_document(filename,content):
    verified=hashlib.sha256(content).hexdigest()==CF_SHA
    pages=extract_pages(filename,content)
    units=parse_pages(pages,verified)
    if not units: raise ValueError('Nenhum texto extraível. PDF digitalizado precisa de OCR prévio.')
    return units,verified


def label(u):
    s='Art. '+u.artigo if u.artigo else 'Texto documental'
    if u.paragrafo: s+=' | '+('parágrafo único' if u.paragrafo=='unico' else '§ '+u.paragrafo)
    if u.inciso: s+=' | inciso '+u.inciso
    if u.alinea: s+=' | alínea '+u.alinea
    return s


def split_text(text,size=140):
    w=text.split()
    return [' '.join(w[i:i+size]) for i in range(0,len(w),size)]


class Index:
    def __init__(self,path):
        self.path=str(path); Path(path).parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS docs(name TEXT PRIMARY KEY, sha TEXT, model TEXT, version TEXT, verified INTEGER);
            CREATE TABLE IF NOT EXISTS units(id INTEGER PRIMARY KEY, filename TEXT REFERENCES docs(name) ON DELETE CASCADE, payload TEXT, article TEXT, scope TEXT, anchor INTEGER);
            CREATE INDEX IF NOT EXISTS unit_lookup ON units(article,scope,filename,anchor);
            CREATE TABLE IF NOT EXISTS vectors(unit_id INTEGER REFERENCES units(id) ON DELETE CASCADE, text TEXT, vector TEXT);''')
    def connect(self):
        db=sqlite3.connect(self.path,timeout=30); db.execute('PRAGMA foreign_keys=ON'); return db
    def documents(self):
        with self.connect() as db:
            return [{'arquivo':n,'trechos':c,'perfil_verificado':bool(v)} for n,c,v in db.execute('SELECT d.name,count(u.id),d.verified FROM docs d LEFT JOIN units u ON u.filename=d.name GROUP BY d.name ORDER BY d.name')]
    def count_chunks(self):
        with self.connect() as db:return db.execute('SELECT count(*) FROM units').fetchone()[0]
    def ensure_model(self,model):
        with self.connect() as db:
            if db.execute('SELECT 1 FROM docs WHERE model<>? LIMIT 1',(model,)).fetchone():raise ValueError('Modelo de embeddings diferente do índice V4.3; reindexe em outro banco.')
    def ingest(self,filename,content,client,model):
        filename=Path(filename).name; sha=hashlib.sha256(content).hexdigest(); self.ensure_model(model)
        with self.connect() as db:
            old=db.execute('SELECT sha,model,version FROM docs WHERE name=?',(filename,)).fetchone()
        if old==(sha,model,VERSION):return {'arquivo':filename,'status':'sem_alteracoes','trechos':0}
        units,verified=parse_document(filename,content)
        pending=[]
        for i,u in enumerate(units):
            meta=' '.join(filter(None,[NAMES.get(u.diploma),u.titulo,u.capitulo,label(u)]))
            for piece in split_text(u.texto):pending.append((i,piece,meta+' '+piece))
        vectors=[]
        for i in range(0,len(pending),16):
            batch=pending[i:i+16]; ans=client.embed(model=model,input=['search_document: '+p[2] for p in batch],truncate=False)
            if len(ans.embeddings)!=len(batch):raise ValueError('Quantidade incorreta de embeddings.')
            vectors.extend([list(map(float,v)) for v in ans.embeddings])
        with self.connect() as db:
            db.execute('DELETE FROM docs WHERE name=?',(filename,)); db.execute('INSERT INTO docs VALUES(?,?,?,?,?)',(filename,sha,model,VERSION,int(verified)))
            ids=[]
            for u in units:
                ids.append(db.execute('INSERT INTO units(filename,payload,article,scope,anchor) VALUES(?,?,?,?,?)',(filename,json.dumps(vars(u),ensure_ascii=False),u.artigo,u.diploma,u.ocorrencia)).lastrowid)
            db.executemany('INSERT INTO vectors VALUES(?,?,?)',[(ids[i],p,json.dumps(v)) for (i,p,_),v in zip(pending,vectors)])
        return {'arquivo':filename,'status':'indexado','trechos':len(units),'perfil_verificado':verified}
    def articles(self,article):
        with self.connect() as db:
            return [(f,Unit(**json.loads(p))) for f,p in db.execute('SELECT filename,payload FROM units WHERE article=? ORDER BY filename,anchor,id',(article,))]
    def semantic(self,query,vector,k,min_score):
        with self.connect() as db:
            rows=db.execute('SELECT u.id,u.filename,u.payload,v.text,v.vector FROM units u JOIN vectors v ON v.unit_id=u.id').fetchall()
        qw=words(query); best={}
        if 'direitos civis' in norm(query):qw|={'individuais','coletivos'}
        for id_,f,p,t,v in rows:
            u=Unit(**json.loads(p)); sem=max(0.,cosine(vector,json.loads(v))); lex=len(qw&words(t+' '+u.capitulo))/max(1,len(qw)); score=.82*sem+.18*lex
            if sem<min_score and lex<.6:continue
            if id_ not in best or score>best[id_][4]:best[id_]=(f,u,sem,lex,score)
        ranked=sorted(best.values(),key=lambda x:x[4],reverse=True)
        return [r for r in ranked if r[4]>=ranked[0][4]-.09][:k] if ranked else []
