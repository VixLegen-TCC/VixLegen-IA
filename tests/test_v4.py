"""Testes sem Ollama: python -m unittest discover -s tests -p test_v4.py -v."""
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.retrieval_v4 import article_ids, exact_article, retrieve
from app.service_v4 import LegalRAG, check_citations


class FakeStore:
    def __init__(self,path):
        self.path=str(path); self.searches=0; self.checked=0
    def ensure_model(self,name): self.checked+=1
    def count_chunks(self): return 6
    def search(self,*args,**kwargs):
        self.searches+=1
        def hit(text,sec,sem,lex):
            return SimpleNamespace(filename='cf.pdf',page=1,section=sec,text=text,semantic_score=sem,lexical_score=lex,score=.7*sem+.3*lex)
        return [hit('Direitos individuais. Todos são iguais.','Art. 5º',.6,.5),hit('Direitos individuais. Todos são iguais.','Art. 5º',.6,.5),hit('Outro assunto.','Art. 134',.2,.7)]


class FakeClient:
    def __init__(self,route,answer='Resposta jurídica [1].'):
        self.route=route; self.answer=answer; self.calls=[]; self.embeds=0
    def chat(self,**kw):
        self.calls.append(kw)
        if kw.get('format')=='json':
            return SimpleNamespace(message=SimpleNamespace(content=json.dumps(self.route)))
        if kw.get('stream'):
            return iter(SimpleNamespace(message=SimpleNamespace(content=p)) for p in [self.answer[:4],self.answer[4:]])
        return SimpleNamespace(message=SimpleNamespace(content=self.answer))
    def embed(self,**kw):
        self.embeds+=1
        return SimpleNamespace(embeddings=[[1.0,0.0]])


class TestV4(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.path=Path(self.tmp.name)/'test.sqlite3'
        with sqlite3.connect(self.path) as db:
            db.executescript('''CREATE TABLE documents(id INTEGER PRIMARY KEY, filename TEXT);
            CREATE TABLE chunks(document_id INTEGER, page INTEGER, section TEXT, content TEXT, embedding TEXT, chunk_no INTEGER);
            INSERT INTO documents VALUES(1,'cf.pdf'),(2,'cc.pdf');''')
            for row in [(1,14,'Art. 5º','Art. 5º Todos são iguais perante a lei. I - igualdade.', '[1,0]',0),
                        (1,15,'Art. 5º','Art. 5º II - ninguém será obrigado senão em virtude de lei.', '[0.8,0.6]',1),
                        (1,20,'Art. 6º','Art. 6º São direitos sociais a educação.', '[1,0]',2),
                        (1,215,'Art. 6º','Art. 6º disposição transitória.', '[0.4,0.9165]',10),
                        (2,2,'Art. 5º','Art. 5º A menoridade cessa.', '[0.6,0.8]',0),
                        (1,115,'Art. 134','Art. 134 Defensoria Pública.', '[0.1,0.9949]',20)]:
                db.execute('INSERT INTO chunks VALUES(?,?,?,?,?,?)',row)
        self.store=FakeStore(self.path)
        self.settings=SimpleNamespace(ollama_url='http://localhost:11434',chat_model='qwen2.5:7b',embedding_model='nomic-embed-text-v2-moe',top_k=4,min_score=.3,db_path=str(self.path))
    def tearDown(self): self.tmp.cleanup()
    def test_article_parse(self):
        self.assertEqual(article_ids('artigo 5º e art. 92-B'),['5','92-B'])
    def test_exact_and_document_filter(self):
        sel=exact_article(self.store,'artigo 5º da Constituição',[1,0])
        self.assertEqual([h.page for h in sel.hits],[14,15]); self.assertFalse(sel.clarification)
    def test_ambiguous_law(self):
        self.assertIn('mais de um arquivo',exact_article(self.store,'artigo 5º',[1,0]).clarification)
    def test_repeat_in_same_file(self):
        sel=exact_article(self.store,'artigo 6º da Constituição',[1,0])
        self.assertEqual([h.page for h in sel.hits],[20]); self.assertIn('outras ocorrências',sel.note)
    def test_page_override(self):
        sel=exact_article(self.store,'artigo 6º da Constituição página 215',[1,0])
        self.assertEqual([h.page for h in sel.hits],[215])
    def test_inciso(self):
        sel=exact_article(self.store,'artigo 5º inciso II da Constituição',[1,0])
        self.assertEqual([h.page for h in sel.hits],[15])
    def test_rerank(self):
        sel=retrieve(self.store,'direitos individuais',[1,0],4,.3)
        self.assertEqual(len(sel.hits),1); self.assertEqual(sel.hits[0].section,'Art. 5º')
    def test_general_no_retrieval(self):
        c=FakeClient({'categoria':'geral','continuacao':False,'pergunta_busca':'olá'},'Olá!')
        rag=LegalRAG(self.settings,client=c,store=self.store)
        r=rag.answer('olá',history=[{'pergunta':'art. 5','resposta':'segredo','tipo':'juridico'}])
        self.assertEqual(r['tipo'],'geral'); self.assertEqual(c.embeds,0); self.assertEqual(self.store.searches,0)
        self.assertNotIn('segredo',c.calls[-1]['messages'][-1]['content'])
    def test_followup_stream_and_api(self):
        c=FakeClient({'categoria':'juridico','continuacao':True,'pergunta_busca':'artigo 5º inciso II da Constituição'})
        rag=LegalRAG(self.settings,client=c,store=self.store); pieces=[]
        r=rag.answer('e o inciso II?',history=[{'pergunta':'artigo 5º da Constituição','resposta':'texto','tipo':'juridico'}],on_token=pieces.append)
        self.assertEqual(''.join(pieces),r['resposta']); self.assertEqual(r['fontes'][0]['pagina'],15)
        self.assertEqual(r['citacoes']['status'],'ids_validos'); self.assertEqual(c.calls[-1]['options']['num_ctx'],4096)
        r2=rag.answer('artigo 5º da Constituição'); self.assertEqual(r2['tipo'],'juridico'); self.assertEqual(len(r2['fontes']),2)
    def test_invalid_ids(self):
        self.assertEqual(check_citations('A [1] B [9]',[{'id':1}])['invalidas'],[9])
        self.assertEqual(check_citations('Sem fonte',[{'id':1}])['status'],'sem_citacoes')

if __name__=='__main__': unittest.main()
