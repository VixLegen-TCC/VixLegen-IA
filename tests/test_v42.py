"""Execute na raiz: python -m unittest discover -s tests -p test_v42.py -v."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from app.service_v42 import LegalRAG, check_text_references
from app.retrieval_v42 import exact_article, register_adct, registered_scopes
from app.memory_v42 import last_reference

INCISO='II – ninguém será obrigado a fazer ou deixar de fazer alguma coisa senão em virtude de lei;'

class FakeStore:
    def __init__(self,path): self.path=str(path); self.searches=0
    def ensure_model(self,name): pass
    def count_chunks(self): return 10
    def search(self,*args,**kwargs):
        self.searches+=1
        return [NS(filename='cf.pdf',page=14,section='Art. 5º',text='Todos são iguais.',semantic_score=.6,lexical_score=.5,score=.57)]

class FakeClient:
    def __init__(self,answer='Há proteção contra imposições sem fundamento legal. [1]',reason='stop'):
        self.calls=[]; self.embeds=0; self.answer=answer; self.reason=reason
    def chat(self,**kw):
        self.calls.append(kw)
        if kw.get('format')=='json':
            q=json.loads(kw['messages'][-1]['content'])['ultima_mensagem']
            route={'categoria':'geral' if 'java' in q.lower() or q=='olá' else 'juridico','continuacao':False,'pergunta_busca':q}
            return NS(message=NS(content=json.dumps(route)),done_reason='stop')
        if kw['stream']:
            return iter([NS(message=NS(content=self.answer[:7]),done_reason=None),NS(message=NS(content=self.answer[7:]),done_reason=self.reason)])
        return NS(message=NS(content=self.answer),done_reason=self.reason)
    def embed(self,**kw):
        self.embeds+=1; return NS(embeddings=[[1.,0.]])

class TestV42(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.path=Path(self.tmp.name)/'test.sqlite3'
        with sqlite3.connect(self.path) as db:
            db.executescript('''CREATE TABLE documents(id INTEGER PRIMARY KEY, filename TEXT, sha256 TEXT);
                CREATE TABLE chunks(document_id INTEGER,page INTEGER,section TEXT,content TEXT,embedding TEXT,chunk_no INTEGER);
                INSERT INTO documents VALUES(1,'cf.pdf','hash1'),(2,'cc.pdf','hash2');''')
            rows=[(1,14,'Art. 5º','Art. 5º Todos são iguais. I – igualdade; '+INCISO+' III – ninguém será submetido a tortura; IV – manifestação do pensamento.', '[1,0]',0),
                  (1,15,'Art. 5º','Art. 5º V – direito de resposta. § 1º II – inciso de parágrafo.', '[1,0]',1),
                  (1,20,'Art. 6º','Art. 6º São direitos sociais a educação e a saúde.', '[1,0]',2),
                  (1,210,'Art. 1º','Art. 1º disposição transitória inicial.', '[1,0]',10),
                  (1,215,'Art. 6º','Art. 6º disposição transitória diferente.', '[1,0]',14),
                  (1,220,'Art. 10','Art. 10 disposição final.', '[1,0]',15),
                  (1,230,'Art. 6º','Art. 6º anexo de outra norma.', '[1,0]',18),
                  (2,2,'Art. 5º','Art. 5º A menoridade cessa.', '[1,0]',0)]
            db.executemany('INSERT INTO chunks VALUES(?,?,?,?,?,?)',rows)
        self.store=FakeStore(self.path)
        self.settings=NS(ollama_url='http://localhost:11434',chat_model='qwen2.5:7b',embedding_model='nomic-embed-text-v2-moe',top_k=4,min_score=.3,db_path=str(self.path))
        self.client=FakeClient(); self.rag=LegalRAG(self.settings,client=self.client,store=self.store)
    def tearDown(self): self.tmp.cleanup()
    def turn(self,q,r): return dict(pergunta=q,resposta=r['resposta'],tipo=r['tipo'],consulta=r['consulta'],referencia=r['referencia'],pendencia=r['pendencia'])
    def first(self):
        q='Quais direitos estão previstos no artigo 5º da Constituição Federal?'
        return [self.turn(q,self.rag.answer(q))]
    def test_literal_stream_one_generation(self):
        hist=self.first(); before=len(self.client.calls); pieces=[]
        r=self.rag.answer('e o inciso II?',history=hist,on_token=pieces.append)
        self.assertEqual(len(self.client.calls)-before,1)
        self.assertEqual(''.join(pieces),r['resposta']); self.assertEqual(r['texto_legal'][0]['texto'],INCISO)
        self.assertIn(INCISO,r['resposta']); self.assertEqual(r['referencia']['inciso'],'II')
        self.assertTrue(r['texto_legal'][0]['fronteira_confirmada'])
        self.assertNotIn('Busca direta',self.client.calls[-1]['messages'][-1]['content'])
    def test_example_and_explanation(self):
        h=self.first(); r=self.rag.answer('e o inciso II?',history=h); h.append(self.turn('e o inciso II?',r))
        for q,kind in [('pode explicar melhor?','explicacao'),('Me dê um exemplo','exemplo')]:
            r=self.rag.answer(q,history=h); h.append(self.turn(q,r)); self.assertEqual(r['intencao'],kind)
            self.assertEqual(r['referencia']['inciso'],'II')
        self.assertIn('exemplo hipotético concreto',self.client.calls[-1]['messages'][-1]['content'])
        self.assertIn('Exemplo hipotético e explicação:',r['resposta'])
    def test_transcription_without_generation(self):
        r=self.rag.answer('Transcreva o inciso II do artigo 5º da Constituição Federal')
        self.assertEqual(r['citacoes']['status'],'transcricao_direta_sem_geracao')
        self.assertEqual(r['texto_legal'][0]['texto'],INCISO); self.assertEqual(len(self.client.calls),1)
    def test_pending_confirmation(self):
        r=self.rag.answer('e o inciso II?'); self.assertIsNotNone(r['pendencia'])
        self.assertEqual(self.client.embeds,0)
        r=self.rag.answer('isso',history=[self.turn('e o inciso II?',r)])
        self.assertEqual(r['referencia']['artigo'],'5'); self.assertEqual(r['referencia']['inciso'],'II')
    def test_ambiguity_and_choice(self):
        r=self.rag.answer('artigo 6º da Constituição Federal'); self.assertEqual(len(r['pendencia']['opcoes']),3)
        h=[self.turn('artigo 6º',r)]; r=self.rag.answer('sim',history=h); self.assertIsNotNone(r['pendencia'])
        h.append(self.turn('sim',r)); r=self.rag.answer('a primeira',history=h)
        self.assertEqual(r['fontes'][0]['pagina'],20); self.assertIsNone(r['pendencia'])
    def test_choose_page(self):
        r=self.rag.answer('artigo 6º da Constituição Federal')
        r=self.rag.answer('página 215',history=[self.turn('artigo 6º',r)])
        self.assertEqual(r['fontes'][0]['pagina'],215)
    def test_scope_and_followup(self):
        register_adct(self.store,'cf.pdf',210,220)
        h=self.first(); self.assertEqual(last_reference(h)['diploma'],'CF')
        r=self.rag.answer('e o artigo 6?',history=h); self.assertEqual(r['fontes'][0]['pagina'],20)
        self.assertEqual(r['referencia']['diploma'],'CF')
        r=self.rag.answer('artigo 6º do ADCT'); self.assertEqual(r['fontes'][0]['pagina'],215)
        self.assertEqual(r['referencia']['diploma'],'ADCT')
    def test_registry_hash_invalidates(self):
        register_adct(self.store,'cf.pdf',210,220)
        with sqlite3.connect(self.path) as db: db.execute("UPDATE documents SET sha256='new' WHERE id=1")
        self.assertEqual(registered_scopes(self.store),{})
    def test_adct_without_registry(self):
        r=self.rag.answer('artigo 6º do ADCT'); self.assertFalse(r['fontes']); self.assertIn('/adct',r['resposta'])
    def test_general_isolation(self):
        h=self.first(); before=self.client.embeds
        r=self.rag.answer('como faço um for em Java?',history=h)
        self.assertEqual(r['tipo'],'geral'); self.assertEqual(self.client.embeds,before)
        h.append(self.turn('Java',r)); self.assertIsNone(last_reference(h))
        r=self.rag.answer('e o inciso II?',history=h); self.assertFalse(r['fontes']); self.assertIsNotNone(r['pendencia'])
    def test_length(self):
        self.client.reason='length'; r=self.rag.answer('artigo 5º da Constituição Federal',on_token=lambda x:None)
        self.assertTrue(r['interrompida_por_limite']); self.assertTrue(any('limite de tokens' in w for w in r['avisos']))
    def test_invalid_quote_and_id(self):
        self.client.answer='Art. 999, inciso X: "nãoce ninguém" [99]'
        r=self.rag.answer('inciso II do artigo 5º da Constituição Federal')
        self.assertEqual(r['citacoes']['invalidas'],[99]); self.assertEqual(r['citacoes']['artigos_sem_identificacao'],['999'])
        self.assertEqual(r['citacoes']['incisos_sem_marcador'],['X']); self.assertTrue(r['citacoes']['citacoes_literais_nao_encontradas'])
        self.assertEqual(r['texto_legal'][0]['texto'],INCISO)
    def test_model_locked(self):
        self.settings.chat_model='outro'
        with self.assertRaises(ValueError): LegalRAG(self.settings,client=self.client,store=self.store)
    def test_page_outside_mapped_scope(self):
        register_adct(self.store,'cf.pdf',210,220)
        r=exact_article(self.store,'artigo 6 da Constituição página 215',[1,0]); self.assertFalse(r.hits)
    def test_unconfirmed_end_is_labeled(self):
        r=self.rag.answer('inciso IV do artigo 5º da Constituição Federal')
        self.assertFalse(r['texto_legal'][0]['fronteira_confirmada']); self.assertIn('possivelmente parcial',r['resposta'])

if __name__=='__main__': unittest.main()
