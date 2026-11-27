"""Testes da interface em Chromium com API simulada; não requer MySQL nem Ollama."""
import pathlib, unittest, os
from playwright.sync_api import sync_playwright
ROOT=pathlib.Path(__file__).resolve().parents[1]
SCRIPT=(ROOT/'Frontend/chat-v7.js').read_text()
HTML='''<button id="nav" data-target="sec-ia">IA</button><section id="sec-ia"><div id="v7Conversations"></div><button id="v7New">Nova</button><button id="v7Close">Encerrar</button><button id="v7Health">Health</button><p class="v7-privacy"></p><div id="v7Title"></div><div id="v7Status"></div><div id="chatMessages"></div><textarea id="chatInput"></textarea><button id="btnEnviarChat">Enviar</button></section>'''
MOCK='''let account='A', seq=0, db={A:{},B:{}}, calls=[],delay=false,pending=null;
const api=async(path,opts={})=>{const a=account, m=opts.method||'GET'; calls.push([a,path,m]);const data=db[a];const parts=path.split('/');
if(path.endsWith('/health'))return {status:'ok',ollama:{disponivel:true},base_juridica_pronta:true,modelo:'qwen2.5:7b',unidades_indexadas:3330};
if(path.endsWith('/sessoes')){if(m==='GET')return Object.values(data).map(({conversa_id,titulo})=>({conversa_id,titulo}));const id='00000000-0000-4000-8000-'+String(++seq).padStart(12,'0');return data[id]={conversa_id:id,titulo:'Nova conversa',turnos:[]};}
const id=parts[4], item=data[id]; if(!item)throw Object.assign(new Error('não encontrado'),{status:404});
if(parts.length===5)return item;
if(parts[5]==='encerrar'){delete data[id];return null;}
if(parts[5]==='titulo'){item.titulo=JSON.parse(opts.body).titulo;return item;}
const q=JSON.parse(opts.body).mensagem;const r={conversa_id:id,resposta:'Resposta '+q+' <img src=x onerror=alert(1)>',tipo:'juridico',fontes:[{id:1,arquivo:'cf.pdf',trecho:'texto literal',citada:true}]};if(item.titulo==='Nova conversa')item.titulo=q;item.turnos.push({pergunta:q,resultado:r});
if(delay)return new Promise(resolve=>{pending=()=>resolve(r);});return r;};
const ui=window.VixChatV7.create({api,authenticated:()=>!!account});document.querySelector('#btnEnviarChat').onclick=()=>ui.send();window.switchAccount=a=>{account=a;ui.reset();};'''
class FrontTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw=sync_playwright().start();cls.browser=cls.pw.chromium.launch(executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),headless=True,args=['--no-sandbox'])
    @classmethod
    def tearDownClass(cls):cls.browser.close();cls.pw.stop()
    def setUp(self):
        self.p=self.browser.new_page();self.p.set_content(HTML+'<script>'+SCRIPT+'</script><script>'+MOCK+'</script>');self.p.click('#nav');self.ready()
    def tearDown(self):self.p.close()
    def ready(self):self.p.wait_for_function("!document.querySelector('#btnEnviarChat').disabled")
    def send(self,q):self.p.fill('#chatInput',q);self.p.click('#btnEnviarChat');self.ready()
    def test_reopen(self):
        self.send('Artigo 5º');self.send('inciso II');self.p.evaluate("ui.reset()");self.p.click('#nav');self.ready();self.assertIn('Resposta inciso II',self.p.locator('#chatMessages').inner_text());self.assertEqual(self.p.locator('details').count(),2);self.assertEqual(self.p.locator('#chatMessages img').count(),0)
    def test_multiple(self):
        self.send('Constituição');self.p.click('#v7New');self.send('Java');self.p.locator('.v7-conversation').last.click();self.ready();self.assertIn('Constituição',self.p.locator('#chatMessages').inner_text());self.assertNotIn('Resposta Java',self.p.locator('#chatMessages').inner_text())
    def test_rename_delete(self):
        self.send('Teste');self.p.once('dialog',lambda d:d.accept('Título novo'));self.p.click('#v71Rename');self.ready();self.assertEqual(self.p.locator('#v7Title').inner_text(),'Título novo');self.p.once('dialog',lambda d:d.accept());self.p.click('#v7Close');self.ready();self.assertEqual(self.p.evaluate('Object.keys(db.A).length'),0);self.assertNotIn('Resposta Teste',self.p.locator('#chatMessages').inner_text())
    def test_accounts(self):
        self.send('Privado A');self.p.evaluate("switchAccount('B')");self.p.click('#nav');self.ready();self.assertNotIn('Privado A',self.p.locator('#chatMessages').inner_text());self.send('Privado B');self.p.evaluate("switchAccount('A')");self.p.click('#nav');self.ready();self.assertIn('Privado A',self.p.locator('#chatMessages').inner_text());self.assertNotIn('Privado B',self.p.locator('#chatMessages').inner_text())
    def test_late(self):
        self.p.evaluate('delay=true');self.p.fill('#chatInput','Privado A');self.p.click('#btnEnviarChat');self.p.wait_for_function('pending!==null');self.p.evaluate("switchAccount('B'); pending()");self.p.click('#nav');self.ready();self.assertNotIn('Privado A',self.p.locator('#chatMessages').inner_text())
if __name__=='__main__':unittest.main(verbosity=2)
