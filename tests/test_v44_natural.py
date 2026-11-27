"""Regressão de naturalidade; Ollama simulado, não mede qualidade do modelo real."""
import json
import test_v44 as fixtures
from app.validation_v44 import validate_compact
import unittest

class Natural(unittest.TestCase):
    def setUp(self):
        self.env=fixtures.Test(); self.env.setUp(); self.addCleanup(self.env.tearDown)
        self.q='inciso II do artigo 5 de exemplo.txt, ocorrência 1'
        self.r=self.env.inc(); self.sources=self.r['fontes']
    def payload(self,claim='O princípio da legalidade protege contra imposições arbitrárias.',example='Imagine uma prefeitura que exige uma taxa sem base normativa. A situação ilustra por que se exige fundamento jurídico para uma cobrança.'):
        return json.dumps({'explicacao':claim,'exemplo':example},ensure_ascii=False)
    def test_paraphrase_example_no_overlap(self):
        raw=self.payload(); claims,errors=validate_compact(raw,self.sources,'stop',True)
        self.assertFalse(errors); self.assertTrue(claims[0]['ancora_lexical_fraca'])
        self.env.c.answers=[(raw,'stop')]
        r=self.env.ask('Me dê um exemplo',[fixtures.turn(self.q,self.r)])
        self.assertEqual(r['status_resposta'],'gerada'); self.assertIn('Exemplo hipotético:',r['explicacao']);self.assertIn('prefeitura',r['resposta']);self.assertFalse(r['citacoes']['verificacao_semantica'])
        self.assertTrue(any('baixa correspondência lexical' in w for w in r['avisos']))
        self.assertFalse(r['explicacao'].endswith('[1]'))
        self.assertEqual(self.env.c.calls[-1]['options']['temperature'],.3)
    def test_normal_no_overlap_still_rejected(self):
        _,errors=validate_compact(self.payload(example=''),self.sources,'stop')
        self.assertIn('explicação sem âncora lexical na fonte indicada',errors)
    def test_example_not_blank(self):
        _,errors=validate_compact(self.payload(example=''),self.sources,'stop',True)
        self.assertIn('exemplo hipotético ausente',errors)
    def test_example_chinese(self):
        _,errors=validate_compact(self.payload(example='Imagine que 监控系统.'),self.sources,'stop',True)
        self.assertIn('caracteres de alfabeto não latino',errors)
    def test_example_wrong_ref(self):
        _,errors=validate_compact(self.payload(example='O inciso IV prevê uma situação.'),self.sources,'stop',True)
        self.assertIn('numeração de dispositivo gerada pelo modelo',errors)
    def test_example_categorical(self):
        _,errors=validate_compact(self.payload(example='A cobrança é ilegal.'),self.sources,'stop',True)
        self.assertIn('conclusão categórica em exemplo hipotético',errors)
    def test_example_manual_citation(self):
        _,errors=validate_compact(self.payload(example='Imagine uma taxa [9].'),self.sources,'stop',True)
        self.assertIn('citação manual na explicação',errors)
    def test_more_detail(self):
        claim=('Ninguém pode ser obrigado a fazer algo sem que haja fundamento em lei. '
               'Essa exigência limita imposições arbitrárias, pois uma determinação não deve depender apenas da vontade de quem a formula. '
               'A disposição estabelece uma proteção geral, mas não especifica todos os requisitos de cada obrigação. '
               'Para analisar uma situação particular, é necessário examinar as regras aplicáveis.')
        self.env.c.answers=[(self.payload(claim, ''),'stop')]
        r=self.env.inc(); self.assertEqual(r['status_resposta'],'gerada');self.assertIn(claim,r['explicacao'])
        opts=self.env.c.calls[-1]['options']; self.assertEqual(opts['num_predict'],850);self.assertEqual(opts['temperature'],.15);self.assertEqual(opts['num_ctx'],4096)
    def test_example_retry_preserves_content(self):
        self.env.c.answers=[(self.payload(example=''),'stop'),(self.payload(),'stop')]
        r=self.env.ask('Me dê um exemplo',[fixtures.turn(self.q,self.r)])
        self.assertEqual(r['status_resposta'],'gerada');self.assertIn('Preserve o conteúdo útil',self.env.c.calls[-1]['messages'][-1]['content'])
    def test_general_temperature(self):
        self.env.ask('Como faço um for em Java?'); self.assertEqual(self.env.c.calls[-1]['options']['temperature'],.4)
