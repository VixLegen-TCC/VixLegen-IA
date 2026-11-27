"""Regressão da V4.4: paráfrases sem sobreposição lexical em consultas exatas."""
import json
import unittest
import test_v44 as fixtures
from app.validation_v44 import validate_compact

class Anchor(unittest.TestCase):
    def setUp(self):
        self.env=fixtures.Test(); self.env.setUp(); self.addCleanup(self.env.tearDown)
        self.q='inciso II do artigo 5 de exemplo.txt, ocorrência 1'
        self.r=self.env.inc(); self.sources=self.r['fontes']
    def payload(self,claim='O princípio da legalidade protege contra imposições arbitrárias.',example=''):
        return json.dumps({'explicacao':claim,'exemplo':example},ensure_ascii=False)
    def test_exact_paraphrase_advisory(self):
        self.env.c.answers=[(self.payload(),'stop')]
        pieces=[];r=self.env.ask('e o inciso II',[fixtures.turn(self.q,self.r)],pieces.append)
        self.assertEqual(r['status_resposta'],'gerada'); self.assertEqual(r['validacao'],'estrutura_validada_ancora_fraca')
        self.assertIn('interpretação não verificada',r['resposta']); self.assertIn('legalidade',r['explicacao'])
        self.assertTrue(r['afirmacoes'][0]['ancora_lexical_fraca']);self.assertFalse(r['citacoes']['verificacao_semantica'])
        self.assertEqual(''.join(pieces),r['resposta']);self.assertFalse(self.env.c.answers)
    def test_default_still_rejects(self):
        _,err=validate_compact(self.payload(),self.sources,'stop');self.assertIn('explicação sem âncora lexical na fonte indicada',err)
    def test_multi_still_rejects(self):
        r=self.env.ask('transcreva artigo 5 de exemplo.txt, ocorrência 1');raw=json.dumps({'itens':[{'fonte':3,'explicacao':'O princípio da legalidade protege contra imposições arbitrárias.','exemplo':''}]})
        _,err=validate_compact(raw,r['fontes'],'stop',advisory_anchor=True);self.assertIn('explicação sem âncora lexical na fonte indicada',err)
    def test_wrong_ref_block(self):
        self.env.c.answers=[(self.payload('O inciso IV protege contra imposições arbitrárias.'),'stop')]*2
        r=self.env.inc();self.assertEqual(r['status_resposta'],'somente_fontes');self.assertFalse(r['afirmacoes'])
    def test_foreign_script_block(self):
        self.env.c.answers=[(self.payload('法律原则'),'stop')]*2; self.assertEqual(self.env.inc()['status_resposta'],'somente_fontes')
    def test_truncated_block(self):
        self.env.c.answers=[(self.payload(),'length')]*2;self.assertEqual(self.env.inc()['status_resposta'],'somente_fontes')
    def test_example_after_weak_paraphrase(self):
        self.env.c.answers=[(self.payload(),'stop')];r=self.env.inc()
        self.env.c.answers=[(self.payload(example='Imagine uma prefeitura que exige uma taxa sem base normativa. A situação ilustra a necessidade de fundamento jurídico.'),'stop')]
        x=self.env.ask('Me dê um exemplo',[fixtures.turn(self.q,r)]);self.assertEqual(x['referencia']['inciso'],'II');self.assertIn('prefeitura',x['explicacao']);self.assertEqual(x['status_resposta'],'gerada')
    def test_manual_citation_block(self):
        _,err=validate_compact(self.payload('Proteção contra arbitrariedades [9].'),self.sources,'stop',advisory_anchor=True);self.assertIn('citação manual na explicação',err)
    def test_example_categorical_block(self):
        _,err=validate_compact(self.payload(example='A cobrança é ilegal.'),self.sources,'stop',True,advisory_anchor=True);self.assertIn('conclusão categórica em exemplo hipotético',err)
