"""Regressão V4.4 sem servidor Ollama (cliente simulado)."""
import json, os, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace as NS
from app.index_v43 import Index, parse_document
from app.service_v44 import LegalRAG, thematic_selection
from app.validation_v44 import validate_payload, validate_compact, response_schema

SAMPLE='''Art. 5º Todos são iguais perante a lei.
I – homens e mulheres são iguais em direitos e obrigações;
II – ninguém será obrigado a fazer ou deixar de fazer alguma coisa senão em virtude de lei;
III – ninguém será submetido a tortura;
§ 1º Regra adicional.
Art. 6º São direitos sociais a educação, a saúde, a alimentação e o trabalho.
Parágrafo único. Renda básica familiar.
ATO DAS DISPOSIÇÕES CONSTITUCIONAIS TRANSITÓRIAS
Art. 5º Regra transitória das eleições, nos termos do art. 16.
'''

def payload(sid=1,quote='ninguém será obrigado a fazer',claim='Ninguém pode ser obrigado a fazer algo sem fundamento em lei.',example=''):
    return json.dumps({'itens':[{'fonte':sid,'evidencia':quote,'explicacao':claim,'exemplo':example}]},ensure_ascii=False)

class Fake:
    def __init__(self):self.calls=[]; self.embeds=0; self.answers=[]
    def embed(self,**kw):
        self.embeds+=1; return NS(embeddings=[[1.,0.]]*(len(kw['input']) if isinstance(kw['input'],list) else 1))
    def chat(self,**kw):
        self.calls.append(kw); sys=kw['messages'][0]['content']; msg=kw['messages'][-1]['content']
        if 'ultima_mensagem' in msg and 'Classifique' in sys:
            q=json.loads(msg)['ultima_mensagem']; t=json.dumps({'categoria':'geral' if 'java' in q.lower() else 'juridico','continuacao':False});reason='stop'
        elif self.answers:t,reason=self.answers.pop(0)
        elif kw.get('format')=='json' or isinstance(kw.get('format'),dict):
            data=json.JSONDecoder().raw_decode(msg)[0]; src=data['excertos'][0]; text=src['texto'];t=payload(src['id'],text,text, 'Uma situação hipotética ilustra a regra.' if 'hipotético' in data['tarefa'] else '');reason='stop'
        else:t,reason='Exemplo de Java.', 'stop'
        # Adapt the earlier fixture to the constrained shape actually requested.
        if isinstance(kw.get('format'),dict):
            obj=json.loads(t)
            if isinstance(obj,dict) and isinstance(obj.get('itens'),list):
                items=[{k:v for k,v in item.items() if k!='evidencia'} for item in obj['itens']]
                if 'itens' in kw['format']['properties']:
                    t=json.dumps({'itens':items},ensure_ascii=False)
                elif len(items)==1 and items[0].get('fonte')==json.loads(msg)['excertos'][0]['id']:
                    t=json.dumps({k:v for k,v in items[0].items() if k!='fonte'},ensure_ascii=False)
        if kw['stream']:return iter([NS(message=NS(content=t),done_reason=reason)])
        return NS(message=NS(content=t),done_reason=reason)

def turn(q,r):return {'pergunta':q,**{k:r[k] for k in ('resposta','tipo','consulta','referencia','pendencia')}}

class Test(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();p=Path(self.tmp.name)/'base.sqlite3';self.store=Index(p);self.c=Fake()
        self.store.ingest('exemplo.txt',SAMPLE.encode(),self.c,'nomic-embed-text-v2-moe')
        self.rag=LegalRAG(NS(chat_model='qwen2.5:7b',embedding_model='nomic-embed-text-v2-moe',ollama_url='http://localhost:11434',db_path=str(p),top_k=4,min_score=.3),client=self.c,store=self.store)
    def tearDown(self):self.tmp.cleanup()
    def ask(self,q,h=None,callback=None):return self.rag.answer(q,history=h,on_token=callback)
    def inc(self):return self.ask('inciso II do artigo 5 de exemplo.txt, ocorrência 1')
    def test_exact_no_embedding(self):
        n=self.c.embeds;r=self.inc();self.assertEqual(n,self.c.embeds);self.assertEqual(r['referencia']['inciso'],'II');self.assertEqual(r['validacao'],'evidencias_textuais_validas')
    def test_single_source_flat_schema(self):
        self.c.answers=[(json.dumps({'explicacao':'A obrigação de fazer algo precisa de fundamento em lei.','exemplo':''}),'stop')]
        r=self.inc();self.assertEqual(r['status_resposta'],'gerada')
        self.assertEqual(set(self.c.calls[-1]['format']['required']),{'explicacao','exemplo'})
        self.assertEqual(r['afirmacoes'][0]['evidencia'],r['fontes'][0]['trecho'])
        self.assertEqual(r['afirmacoes'][0]['evidencia_origem'],'excerto_associado_pelo_python')
    def test_malformed_then_flat(self):
        self.c.answers=[('{}','stop'),(json.dumps({'explicacao':'A obrigação de fazer algo precisa de fundamento em lei.','exemplo':''}),'stop')]
        r=self.inc();self.assertEqual(r['status_resposta'],'gerada')
    def test_matching_reference(self):
        self.c.answers=[(json.dumps({'explicacao':'O inciso II exige fundamento em lei para obrigar alguém a fazer algo.','exemplo':''}),'stop')]
        r=self.inc();self.assertEqual(r['status_resposta'],'gerada')
    def test_ordinal_not_foreign_script(self):
        self.c.answers=[(json.dumps({'explicacao':'O Art. 5º exige fundamento em lei para obrigar alguém a fazer algo.','exemplo':''},ensure_ascii=False),'stop')]
        self.assertEqual(self.inc()['status_resposta'],'gerada')
    def test_wrong_paragraph_compact(self):
        r=self.inc();raw=json.dumps({'explicacao':'§ 4 exige fundamento em lei para obrigar alguém a fazer algo.','exemplo':''})
        _,errors=validate_compact(raw,r['fontes'],'stop');self.assertIn('numeração de dispositivo gerada pelo modelo',errors)
    def test_wrong_reference_compact(self):
        self.c.answers=[(json.dumps({'explicacao':'O inciso IV exige fundamento em lei para obrigar alguém a fazer algo.','exemplo':''}),'stop')]*2
        r=self.inc();self.assertEqual(r['status_resposta'],'somente_fontes')
    def test_multi_source_schema(self):
        r=self.ask('artigo 5 de exemplo.txt, ocorrência 1');self.assertEqual(r['status_resposta'],'gerada')
        self.assertIn('itens',self.c.calls[-1]['format']['properties'])
    def test_wrong_multi_id_compact(self):
        r=self.ask('transcreva artigo 5 de exemplo.txt, ocorrência 1')
        raw=json.dumps({'itens':[{'fonte':999,'explicacao':'Regra legal.','exemplo':''}]})
        _,errors=validate_compact(raw,r['fontes'],'stop');self.assertIn('ID de fonte inexistente',errors)
    def test_wrong_id_retry(self):
        self.c.answers=[(payload(9),'stop'),(payload(),'stop')];r=self.inc();self.assertEqual(r['citacoes']['citadas'],[1]);self.assertNotIn('[9]',r['resposta'])
    def test_wrong_evidence(self):
        r=self.inc();_,err=validate_payload(payload(1,'homens e mulheres são iguais'),r['fontes'],'stop');self.assertIn('evidência literal ausente na fonte indicada',err)
    def test_mismatched_claim(self):
        r=self.inc();_,err=validate_payload(payload(claim='Homens e mulheres possuem igualdade de direitos e obrigações.'),r['fontes'],'stop');self.assertTrue(err)
    def test_chinese_retry(self):
        self.c.answers=[(payload(claim='Imagine que 监控系统'),'stop'),(payload(),'stop')];r=self.inc();self.assertNotIn('监',r['resposta']);self.assertEqual(r['status_resposta'],'gerada')
    def test_chinese_escaped(self):
        r=self.inc();raw=json.dumps({'itens':[{'fonte':1,'evidencia':'ninguém será obrigado a fazer','explicacao':'错误','exemplo':''}]});_,err=validate_payload(raw,r['fontes'],'stop');self.assertIn('caracteres de alfabeto não latino',err)
    def test_reject_never_stream(self):
        self.c.answers=[(payload(9),'stop')]*2;pieces=[];r=self.ask('inciso II do artigo 5 de exemplo.txt, ocorrência 1',callback=pieces.append);self.assertEqual(r['status_resposta'],'somente_fontes');self.assertEqual(''.join(pieces),r['resposta']);self.assertNotIn('[9]',r['resposta']);self.assertFalse(r['afirmacoes'])
    def test_length(self):
        self.c.answers=[(payload(),'length')]*2;r=self.inc();self.assertTrue(r['interrompida_por_limite']);self.assertEqual(r['validacao'],'rejeitada')
    def test_example_required(self):
        q='inciso II do artigo 5 de exemplo.txt, ocorrência 1';r=self.ask(q);self.c.answers=[(payload(),'stop'),(payload(example='Imagine uma cobrança sem fundamento em lei; o dispositivo ilustra a exigência de base legal.'),'stop')];r=self.ask('me de um exemplo',[turn(q,r)]);self.assertIn('Exemplo hipotético:',r['explicacao']);self.assertEqual(r['referencia']['inciso'],'II')
    def test_example_categorical_rejected(self):
        r=self.inc();_,err=validate_payload(payload(example='Uma câmera é ilegal.'),r['fontes'],'stop',True);self.assertIn('conclusão categórica em exemplo hipotético',err)
    def test_no_model_transcription(self):
        n=len(self.c.calls);r=self.ask('transcreva artigo 6 de exemplo.txt');self.assertEqual(n,len(self.c.calls));self.assertIn('alimentação',r['resposta']);self.assertEqual(r['status_resposta'],'transcricao')
    def test_adct(self):
        r=self.ask('artigo 5 do ADCT');self.assertEqual(r['referencia']['diploma'],'ADCT');self.assertIn('eleições',r['resposta'])
    def test_wrong_filename(self):
        r=self.ask('artigo 5 do ADCT de inexistente.pdf');self.assertFalse(r['fontes'])
    def test_general_context(self):
        q='Como faço um for em Java?';r=self.ask(q);h=[turn(q,r)];r=self.ask('pode explicar melhor?',h);h.append(turn('pode explicar melhor?',r));r=self.ask('me de um exemplo',h);self.assertEqual(r['consulta'],q);self.assertEqual(r['tipo'],'geral');self.assertEqual(r['tempos_s']['roteamento'],0.);self.assertIsNone(r['referencia'])
    def test_general_isolation(self):
        q='inciso II do artigo 5 de exemplo.txt, ocorrência 1';r=self.ask(q);r=self.ask('Como faço um for em Java?',[turn(q,r)]);self.assertEqual(r['tipo'],'geral');self.assertNotIn('exemplo.txt',self.c.calls[-1]['messages'][-1]['content'])
    def test_other_document(self):
        self.store.ingest('contrato.txt','Art. 1º O aluguel mensal é de mil reais.\nArt. 2º O prazo é de doze meses.'.encode(),self.c,'nomic-embed-text-v2-moe');r=self.ask('transcreva artigo 2 de contrato.txt');self.assertIn('doze meses',r['resposta']);self.assertEqual(r['fontes'][0]['arquivo'],'contrato.txt')
    def test_schema_json(self):
        r=self.inc();json.dumps(r,ensure_ascii=False);self.assertEqual(r['versao_contrato'],'4.4');self.assertFalse(r['citacoes']['verificacao_semantica'])
    def test_numbered_reference_block(self):
        r=self.inc();_,err=validate_payload(payload(claim='O inciso IV exige lei para obrigar alguém a fazer algo.'),r['fontes'],'stop');self.assertIn('numeração de dispositivo gerada pelo modelo',err)

@unittest.skipUnless(os.getenv('RAG_TEST_PDF'),'Defina RAG_TEST_PDF para PDF real.')
class Real(unittest.TestCase):
    def test_selection(self):
        units,verified=parse_document('cf.pdf',Path(os.environ['RAG_TEST_PDF']).read_bytes());self.assertTrue(verified);a=[u for u in units if u.diploma=='CF' and u.artigo=='5'];s=thematic_selection(a,'O que estabelece o artigo 5º da Constituição Federal?');self.assertEqual(len(s),8);self.assertEqual(s[0].tipo,'caput');self.assertGreater(max(u.pagina for u in s),15)
