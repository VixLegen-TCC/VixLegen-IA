"""Testes locais. Na raiz: python -m unittest discover -s tests -p test_v43.py -v"""
import json,os,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace as NS
from app.index_v43 import Index,parse_document,parse_pages
from app.service_v43 import LegalRAG,validate
from app.retrieval_v42 import roman

SAMPLE='''Art. 5º Todos são iguais perante a lei.
I – primeiro direito;
II – ninguém será obrigado a fazer ou deixar de fazer alguma coisa senão em virtude de lei;
III – proteção;
a) primeiro item;
§ 1º regra adicional:
I – outro direito;
II – outra regra;
a) detalhe;
Art. 6º São direitos sociais a educação, a saúde, a alimentação e o trabalho.
Parágrafo único. Renda básica familiar.
ATO DAS DISPOSIÇÕES CONSTITUCIONAIS TRANSITÓRIAS
Art. 5º Regra transitória das eleições, nos termos do art. 16.
Art. 6º Outro dispositivo transitório.
'''
class Client:
    def __init__(self,answers=None):self.calls=[];self.answers=list(answers or []);self.embeds=0
    def embed(self,**kw):
        self.embeds+=1;return NS(embeddings=[[1.,0.]]*(len(kw['input']) if isinstance(kw['input'],list) else 1))
    def chat(self,**kw):
        self.calls.append(kw)
        if kw.get('format')=='json':
            q=json.loads(kw['messages'][-1]['content'])['ultima_mensagem'];t=json.dumps({'categoria':'geral' if 'java' in q.lower() else 'juridico','continuacao':False,'pergunta_busca':q});reason='stop'
        else:t,reason=self.answers.pop(0) if self.answers else ('A regra limita obrigações sem fundamento legal. [1]','stop')
        if kw['stream']:return iter([NS(message=NS(content=t),done_reason=reason)])
        return NS(message=NS(content=t),done_reason=reason)

def turn(q,r):return {'pergunta':q,**{k:r[k] for k in ('resposta','tipo','consulta','referencia','pendencia')}}

class Test(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();p=Path(self.tmp.name)/'base.sqlite3'; self.index=Index(p);self.c=Client()
        # Este documento de teste tem cabeçalho ADCT; o corpo anterior não é
        # reconhecido como CF sem confirmação. Para testar os escopos, usa o perfil.
        self.index.ingest('exemplo.txt',SAMPLE.encode(),self.c,'nomic-embed-text-v2-moe')
        self.rag=LegalRAG(NS(chat_model='qwen2.5:7b',embedding_model='nomic-embed-text-v2-moe',ollama_url='http://localhost:11434',db_path=str(p),top_k=4,min_score=.3),client=self.c,store=self.index)
    def tearDown(self):self.tmp.cleanup()
    def a(self,q,h=None):return self.rag.answer(q,history=h)
    def first(self):
        q='artigo 5 de exemplo.txt, ocorrência 1';return [turn(q,self.a(q))]
    def test_01_indice_separado(self):self.assertGreater(self.index.count_chunks(),5)
    def test_02_adct(self):self.assertEqual(self.a('artigo 5 do ADCT')['referencia']['diploma'],'ADCT')
    def test_03_ambiguous(self):self.assertEqual(len(self.a('artigo 5 de exemplo.txt')['pendencia']['opcoes']),2)
    def test_04_choice(self):
        q='artigo 5 de exemplo.txt';r=self.a(q);r=self.a('2',[turn(q,r)]);self.assertEqual(r['referencia']['diploma'],'ADCT')
    def test_05_follow_inciso(self):
        r=self.a('E o inciso II?',self.first());self.assertIn('ninguém será obrigado',r['texto_legal'][0]['texto']);self.assertEqual(r['referencia']['inciso'],'II')
    def test_06_paragraph_inciso(self):
        r=self.a('inciso II do parágrafo 1 do artigo 5 de exemplo.txt, ocorrência 1');self.assertIn('outra regra',r['fontes'][0]['trecho'])
    def test_07_alinea(self):
        r=self.a('alínea a do inciso II do § 1º do artigo 5 de exemplo.txt, ocorrência 1');self.assertEqual(r['fontes'][0]['trecho'],'a) detalhe;')
    def test_08_transcribe_no_model(self):
        n=len(self.c.calls);r=self.a('transcreva o artigo 6 de exemplo.txt, ocorrência 2');self.assertEqual(n,len(self.c.calls));self.assertIn('alimentação',r['resposta'])
    def test_09_retry(self):
        self.c.answers=[('Resposta [9]','stop'),('Uma regra extraída da fonte. [1]','stop')];r=self.a('artigo 6 de exemplo.txt, ocorrência 2');self.assertEqual(r['validacao'],'ids_e_referencias_textuais_validos');self.assertNotIn('[9]',r['resposta'])
    def test_10_reject(self):
        self.c.answers=[('Texto inventado [9]','stop')]*2;pieces=[];r=self.rag.answer('artigo 6 de exemplo.txt, ocorrência 2',on_token=pieces.append);self.assertEqual(r['validacao'],'rejeitada');self.assertNotIn('Texto inventado',''.join(pieces));self.assertEqual(''.join(pieces),r['resposta'])
    def test_11_length(self):
        self.c.answers=[('Parcial [1]','length')]*2;r=self.a('artigo 6 de exemplo.txt, ocorrência 2');self.assertTrue(r['interrompida_por_limite']);self.assertEqual(r['validacao'],'rejeitada')
    def test_12_general_continuation(self):
        q='Como faço um for em Java?';r=self.a(q);r=self.a('me de um exemplo',[turn(q,r)]);self.assertEqual(r['tipo'],'geral');self.assertIn('Java',self.c.calls[-1]['messages'][-1]['content']);self.assertEqual(r['tempos_s']['roteamento'],0.)
    def test_13_clear_ref_on_general(self):
        r=self.a('Como faço um for em Java?',self.first());self.assertIsNone(r['referencia'])
    def test_14_missing_inciso(self):
        h=self.first();r=self.a('e o inciso XC?',h);self.assertEqual(r['referencia'],h[-1]['referencia']);self.assertFalse(r['fontes'])
    def test_15_cross_reference(self):
        r=self.a('artigo 5 do ADCT');issues,_=validate('O texto remete ao art. 16. [1]',r['fontes'],'stop');self.assertFalse(issues)
    def test_16_no_false_article(self):
        u=parse_pages([(1,'Art. 1º A regra menciona\nart. 40 da norma.\nI – direito;')]);self.assertFalse(any(x.artigo=='40' for x in u))
    def test_17_repeat(self):
        r=self.a('artigo 5 do ADCT');issues,_=validate(('A mesma frase aparece aqui sempre. '*4)+'[1]',r['fontes'],'stop');self.assertIn('repetição ou excesso de extensão',issues)

@unittest.skipUnless(os.getenv('RAG_TEST_PDF'),'Defina RAG_TEST_PDF para testar o PDF real.')
class RealPDF(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.units,cls.verified=parse_document('cf.pdf',Path(os.environ['RAG_TEST_PDF']).read_bytes())
    def test_profile(self):self.assertTrue(self.verified)
    def test_79_incisos(self):
        a=[x for x in self.units if x.diploma=='CF' and x.artigo=='5' and x.tipo=='inciso' and x.paragrafo is None];self.assertEqual([x.inciso for x in a],[roman(str(i)) for i in range(1,80)]);self.assertEqual(a[-1].pagina,20)
    def test_adct_distinct(self):
        a=[x for x in self.units if x.diploma=='ADCT' and x.artigo=='5'];self.assertEqual(a[0].pagina,214);self.assertEqual(a[-1].pagina,215);self.assertEqual(len(a),6)
    def test_6(self):
        a=[x for x in self.units if x.diploma=='CF' and x.artigo=='6'];self.assertEqual(len(a),2);self.assertIn('alimentação',a[0].texto);self.assertIn('renda básica familiar',a[1].texto)
    def test_no_duplicates(self):
        a=[(x.diploma,x.artigo) for x in self.units if x.tipo=='caput'];self.assertEqual(len(a),len(set(a)))
    def test_no_editorial(self):self.assertFalse(any('Ulysses Guimarães' in x.texto or x.pagina==6 for x in self.units))
