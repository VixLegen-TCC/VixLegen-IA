"""Testes HTTP reais via TestClient; Ollama substituído por cliente simulado.
Execute na raiz: python -m unittest discover -s tests -p test_v5.py -v
"""
import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from uuid import uuid4

from fastapi.testclient import TestClient
from app.api_v5 import create_app, Sessions, MODEL, EMBED
from app.index_v43 import Index
from app.service_v44 import LegalRAG

SAMPLE = '''Art. 5º Todos são iguais perante a lei.
I – homens e mulheres são iguais em direitos e obrigações;
II – ninguém será obrigado a fazer ou deixar de fazer alguma coisa senão em virtude de lei;
Art. 6º São direitos sociais a educação, a saúde e a alimentação.
'''
READY = {'disponivel':True,'chat_instalado':True,'embeddings_instalado':True}


class FakeOllama:
    def __init__(self):
        self.calls=[]; self.fail=False; self.block=False; self.enter=threading.Event(); self.release=threading.Event(); self.truncate=False
    def embed(self, **kwargs):
        return NS(embeddings=[[1.,0.]]*(len(kwargs['input']) if isinstance(kwargs['input'],list) else 1))
    def chat(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            raise ConnectionError('segredo: /caminho/interno')
        if self.block:
            self.enter.set()
            if not self.release.wait(5): raise TimeoutError()
        data=json.loads(kwargs['messages'][-1]['content'])
        reason='stop'
        if 'ultima_mensagem' in data:
            text=json.dumps({'categoria':'geral','continuacao':False,'pergunta_busca':data['ultima_mensagem']})
        elif isinstance(kwargs.get('format'),dict):
            text=json.dumps({'explicacao':'A obrigação de fazer algo precisa de fundamento em lei.', 'exemplo':'Imagine uma taxa sem base legal. É uma situação hipotética.' if 'exemplo' in data['tarefa'] else ''},ensure_ascii=False)
        else:
            text='Exemplo de Java.'; reason='length' if self.truncate else 'stop'
        if kwargs['stream']:
            return iter([NS(message=NS(content=text),done_reason=reason)])
        return NS(message=NS(content=text),done_reason=reason)


def events(text):
    out=[]
    for block in text.split('\n\n'):
        if block.startswith('event: '):
            name, data=block.split('\n',1);out.append((name[7:],json.loads(data[6:])))
    return out


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();p=Path(self.tmp.name)/'db.sqlite3'
        self.store=Index(p);self.fake=FakeOllama()
        self.store.ingest('exemplo.txt',SAMPLE.encode(),self.fake,EMBED)
        self.rag=LegalRAG(NS(chat_model=MODEL,embedding_model=EMBED,ollama_url='http://127.0.0.1:11434',db_path=str(p),top_k=4,min_score=.3,max_file_mb=1),client=self.fake,store=self.store)
        self.app=create_app(self.rag,api_key='teste',probe=lambda r:READY,allowed_hosts=('testserver',))
        self.client=TestClient(self.app,headers={'X-API-Key':'teste'});self.client.__enter__()
        self.addCleanup(self.tmp.cleanup);self.addCleanup(self.client.__exit__,None,None,None)
    def new(self):
        r=self.client.post('/sessions');self.assertEqual(r.status_code,201,r.text);return r.json()['conversa_id']
    def ask(self,s,q,stream=False):
        return self.client.post('/chat/stream' if stream else '/chat',json={'conversa_id':s,'mensagem':q})
    def test_health_documents_normas(self):
        r=self.client.get('/health');self.assertEqual(r.status_code,200);self.assertTrue(r.json()['base_juridica_pronta']);self.assertEqual(r.json()['modelo'],MODEL)
        self.assertEqual(self.client.get('/documents').json()[0]['arquivo'],'exemplo.txt')
        self.assertEqual(self.client.get('/normas').status_code,200)
    def test_openapi(self):
        data=self.client.get('/openapi.json').json();self.assertIn('/chat/stream',data['paths']);self.assertIn('ChatResponse',data['components']['schemas'])
    def test_session_isolation_and_followup(self):
        a,b=self.new(),self.new();r=self.ask(a,'Transcreva o artigo 5 de exemplo.txt').json();self.assertEqual(r['validacao'],'transcricao_direta')
        rb=self.ask(b,'E o inciso II?').json();self.assertIsNone(rb['referencia'])
        ra=self.ask(a,'E o inciso II?').json();self.assertEqual(ra['referencia']['inciso'],'II');self.assertEqual(ra['conversa_id'],a)
    def test_stream_transcription_no_callback(self):
        s=self.new();r=self.ask(s,'Transcreva o artigo 6 de exemplo.txt',True);self.assertEqual(r.status_code,200)
        ev=events(r.text);self.assertEqual([k for k,v in ev],['inicio','resultado']);self.assertIn('alimentação',ev[-1][1]['resposta']);self.assertEqual(self.client.get(f'/sessions/{s}').json()['turnos_em_memoria'],1)
    def test_stream_legal_final_matches_deltas(self):
        s=self.new();r=self.ask(s,'inciso II do artigo 5 de exemplo.txt',True);self.assertEqual(r.status_code,200)
        ev=events(r.text);self.assertEqual(ev[-1][0],'resultado');self.assertEqual(''.join(v['texto'] for k,v in ev if k=='delta'),ev[-1][1]['resposta']);self.assertEqual(ev[-1][1]['validacao'],'evidencias_textuais_validas')
    def test_stream_general(self):
        s=self.new();ev=events(self.ask(s,'Como faço for em Java?',True).text);self.assertEqual(ev[-1][1]['tipo'],'geral');self.assertIn('Java',ev[-1][1]['resposta'])
    def test_reset_delete(self):
        s=self.new();self.ask(s,'Transcreva o artigo 5 de exemplo.txt');self.assertEqual(self.client.post(f'/sessions/{s}/reset').json()['turnos_em_memoria'],0)
        self.assertEqual(self.client.delete(f'/sessions/{s}').status_code,204);self.assertEqual(self.ask(s,'Olá').status_code,404)
    def test_input_validation(self):
        s=self.new();self.assertEqual(self.ask(s,'   ').status_code,422);self.assertEqual(self.ask(s,'x'*4001).status_code,422);self.assertEqual(self.ask(str(uuid4()),'Olá').status_code,404)
        self.assertEqual(self.client.post('/chat',json={'conversa_id':s,'mensagem':'Olá','history':[]}).status_code,422)
    def test_auth_origin_host_and_size(self):
        self.assertEqual(self.client.get('/health',headers={'X-API-Key':'errada'}).status_code,401)
        self.assertEqual(self.client.post('/sessions',headers={'Origin':'https://externo.test'}).status_code,403)
        self.assertEqual(self.client.get('/health',headers={'Host':'externo.test'}).status_code,400)
        self.assertEqual(self.client.post('/chat',content=b'a'*70000).status_code,413)
    def test_ingest_reset_memory(self):
        s=self.new();self.ask(s,'Transcreva o artigo 5 de exemplo.txt')
        r=self.client.post('/ingest',files={'arquivo':('novo.txt',b'Art. 1. Nova regra.','text/plain')});self.assertEqual(r.status_code,200,r.text);self.assertTrue(r.json()['memorias_limpas']);self.assertEqual(self.client.get(f'/sessions/{s}').json()['turnos_em_memoria'],0)
        self.assertEqual(self.client.post('/ingest',files={'arquivo':('novo.txt',b'Art. 1. Nova regra.','text/plain')}).json()['status'],'sem_alteracoes')
    def test_bad_upload(self):
        self.assertEqual(self.client.post('/ingest',files={'arquivo':('x.exe',b'123')}).status_code,415)
        self.assertEqual(self.client.post('/ingest',files={'arquivo':('x.txt',b'')}).status_code,422)
        self.assertEqual(self.client.post('/ingest',files={'arquivo':('x.txt',b'x'*(1024*1024+1))}).status_code,413)
    def test_error_no_history_no_leak(self):
        s=self.new();self.fake.fail=True;r=self.ask(s,'Olá');self.assertEqual(r.status_code,503);self.assertNotIn('segredo',r.text);self.assertEqual(self.client.get(f'/sessions/{s}').json()['turnos_em_memoria'],0)
        ev=events(self.ask(s,'Olá',True).text);self.assertEqual(ev[-1][0],'erro');self.assertNotIn('segredo',str(ev));self.fake.fail=False;self.assertEqual(self.ask(s,'Olá').status_code,200)
    def test_truncated_not_saved(self):
        s=self.new();self.fake.truncate=True;r=self.ask(s,'Como faço for em Java?').json();self.assertEqual(r['status_resposta'],'interrompida');self.assertEqual(self.client.get(f'/sessions/{s}').json()['turnos_em_memoria'],0)
    def test_concurrent_busy(self):
        a,b=self.new(),self.new();self.fake.block=True
        outcome=[];thread=threading.Thread(target=lambda:outcome.append(self.ask(a,'Olá')));thread.start()
        try:
            self.assertTrue(self.fake.enter.wait(3));self.assertEqual(self.ask(b,'Olá').status_code,429);self.assertEqual(self.client.delete(f'/sessions/{a}').status_code,409)
            self.assertEqual(self.client.post('/ingest',files={'arquivo':('novo.txt',b'Art. 1. Nova regra.')}).status_code,429)
        finally:
            self.fake.release.set();thread.join(6)
        self.assertEqual(outcome[0].status_code,200)
    def test_history_bound(self):
        s=self.new()
        for _ in range(8): self.ask(s,'Transcreva o artigo 6 de exemplo.txt')
        self.assertEqual(self.client.get(f'/sessions/{s}').json()['turnos_em_memoria'],6)


class SessionTests(unittest.TestCase):
    def test_ttl_capacity_busy(self):
        from fastapi import HTTPException
        now=[0];ss=Sessions(ttl=10,limit=1,clock=lambda:now[0]);a=ss.create().conversa_id;ss.reserve(a);now[0]=20
        with self.assertRaises(HTTPException) as e:ss.create()
        self.assertEqual(e.exception.status_code,429);ss.complete(a);now[0]=31;b=ss.create().conversa_id;self.assertNotEqual(a,b)
        with self.assertRaises(HTTPException) as e:ss.info(a)
        self.assertEqual(e.exception.status_code,404)
    def test_unavailable_probe(self):
        fake=NS(settings=NS(chat_model=MODEL,embedding_model=EMBED),store=NS(count_chunks=lambda:0))
        with TestClient(create_app(fake,api_key='',probe=lambda r:{'disponivel':False},allowed_hosts=('testserver',))) as c:
            self.assertEqual(c.get('/health').status_code,503)

if __name__=='__main__':unittest.main()
