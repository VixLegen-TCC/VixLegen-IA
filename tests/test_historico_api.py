"""Executar com os testes V5 disponíveis no projeto, após instalar api_v5.py."""
from uuid import uuid4
from fastapi.testclient import TestClient
from app.api_v5 import create_app
from test_v5 import ApiTests, READY

class HistoricoTests(ApiTests):
    def post(self, id, q, h=None, client=None):
        return (client or self.client).post('/chat/historico', json={'conversa_id':id,'mensagem':q,'historico':h or []})
    def test_persisted_restore(self):
        id=str(uuid4()); question='Transcreva o artigo 5 de exemplo.txt'
        r=self.post(id,question);self.assertEqual(r.status_code,200,r.text)
        h=[{'pergunta':question,**{k:r.json()[k] for k in ('resposta','tipo','consulta','referencia','pendencia')}}]
        # Outra instância da API, sem nenhuma sessão anterior em RAM.
        app=create_app(self.rag,api_key='teste',probe=lambda r:READY,allowed_hosts=('testserver',))
        with TestClient(app,headers={'X-API-Key':'teste'}) as c:
            r=self.post(id,'E o inciso II?',h,c); self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(r.json()['referencia']['inciso'],'II');self.assertEqual(r.json()['conversa_id'],id)
            self.assertEqual(c.get(f'/sessions/{id}').status_code,404)
    def test_persisted_no_memory_leak(self):
        id=str(uuid4());self.post(id,'Transcreva o artigo 5 de exemplo.txt')
        r=self.post(str(uuid4()),'E o inciso II?');self.assertEqual(r.status_code,200);self.assertIsNone(r.json()['referencia'])
    def test_persisted_auth(self):
        with TestClient(self.app) as c:
            self.assertEqual(self.post(str(uuid4()),'Olá',client=c).status_code,401)
        app=create_app(self.rag,api_key='',probe=lambda r:READY,allowed_hosts=('testserver',))
        with TestClient(app) as c:
            self.assertEqual(self.post(str(uuid4()),'Olá',client=c).status_code,503)
    def test_persisted_limit(self):
        turn={'pergunta':'x','resposta':'y','tipo':'geral','consulta':'x','referencia':None,'pendencia':None}
        self.assertEqual(self.post(str(uuid4()),'Olá',[turn]*7).status_code,422)
    def test_persisted_gpu_busy(self):
        runtime=self.app.state.runtime;runtime.gpu.acquire()
        try:self.assertEqual(self.post(str(uuid4()),'Olá').status_code,429)
        finally:runtime.gpu.release()
