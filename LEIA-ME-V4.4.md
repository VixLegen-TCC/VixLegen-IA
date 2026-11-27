# RAG Jurídico V4.4 — estabilização para a V5

Atualização incremental da V4.3. O modelo permanece **qwen2.5:7b**, com contexto de 4096, temperatura 0 e timeout de 300 s. O modelo de embeddings e o índice hierárquico existentes não mudam. Sem novas dependências obrigatórias.

## Instalação

1. Encerre o chat V4.3. Faça backup do projeto e do SQLite `data/juridico_v43.sqlite3` (com o chat fechado).
2. Extraia este ZIP na raiz de `rag-juridico-ollama`, mantendo as pastas `app/` e `tests/`. O pacote requer que a V4.3 já esteja instalada; não substitui os arquivos dela. Se `chat_v44.py` já existir, substitua apenas a versão anterior deste arquivo e dos módulos V4.4.
3. Com o ambiente virtual ativo e Ollama disponível, execute `python chat_v44.py`.
4. Rode `/docs` e `/normas`: os documentos da V4.3 devem aparecer normalmente. **Não reindexe** se o índice já estiver preenchido. O caminho padrão continua `data/juridico_v43.sqlite3`; se houver `RAG_DB_PATH` personalizado, o mesmo cálculo de caminho da V4.3 é usado.
5. Para retornar à V4.3, basta `python chat_v43.py`.

Se o índice estiver realmente vazio, use `/add "docs/cf.pdf"`. Se o aviso opcional de fonte CFF aparecer ao indexar PDFs, `python -m pip install fonttools` pode ajudar; não é requisito da V4.4.

## O que mudou

- O Qwen gera JSON estruturado por item (fonte, fragmento de evidência literal, explicação, exemplo opcional). O Python coloca as citações na resposta; o modelo não escreve IDs de citação no texto.
- Validação por item: ID existente nas fontes enviadas ao modelo, trecho de evidência presente na fonte indicada (normalização apenas de espaços), correspondência lexical mínima, detecção de numeração de dispositivos gerada pelo modelo, aspas sem respaldo, excesso de extensão, repetições e caracteres de alfabetos não latinos (incluindo chinês). Exemplo solicitado deve estar presente; há filtro conservador de algumas conclusões categóricas.
- Uma segunda tentativa recebe os motivos da rejeição. Se falhar, apenas as fontes e a mensagem de insuficiência são apresentadas. Explicações jurídicas permanecem retidas até validação. Transcrição direta e chat geral continuam sem essa etapa de validação jurídica.
- Consultas amplas por artigo: caput, unidades com correspondência lexical e amostragem distribuída ao longo do artigo. Continua sendo uma seleção parcial, não uma classificação temática completa. Use `transcreva o artigo ...` para consultar todas as unidades.
- Conversa geral: continuações conservam a consulta/assunto ativo, não apenas a última frase curta. Novos assuntos seguem o roteador. O histórico permanece limitado e explícito, por sessão.
- Consulta por arquivo explícito que não está indexado não cai em outro arquivo com o mesmo diploma.

## Testes manuais (mesma sessão)

```
/docs
/normas
O que estabelece o artigo 5º da Constituição Federal?
E o inciso II?
Me dê um exemplo
E o inciso LXXIX?
E o parágrafo 2?
Transcreva o artigo 6º da Constituição Federal
O que estabelece o artigo 5º do ADCT?
Como faço um for em Java?
Pode explicar melhor?
Me dê um exemplo
/memoria
E o inciso II?
```

Atenção: observe se o exemplo do inciso II está em português e se aparece `evidencias_textuais_validas`. Se o Qwen não passar nas verificações, `rejeitada` e a entrega somente dos excertos são o comportamento previsto, não um erro do chat. As transcrições devem aparecer sem nova geração. O chat geral deve manter Java e depois solicitar artigo/norma se um inciso for pedido sem contexto jurídico.

## Testes automatizados

Na raiz do projeto, com as dependências do projeto instaladas:

```powershell
$env:RAG_TEST_PDF = (Resolve-Path 'docs/cf.pdf').Path
python -m unittest discover -s tests -p 'test_v4*.py' -v
```

Para rodar só a V4.4, substitua o padrão por `test_v44.py`. Os testes usam Ollama simulado e SQLite temporário; não alteram seu índice. A variável RAG_TEST_PDF ativa o teste adicional com a edição STF enviada.

Nesta preparação foram executados 42 testes (23 V4.3 e 19 V4.4, incluindo 7 verificações com o PDF real), com dependências de Ollama, Settings e classe-base V3 simuladas no ambiente de testes. A V4.4 foi escrita sobre o código exato do pacote V4.3 e validada por compilação. O Qwen real ainda deve ser testado no PC.

## Contrato de retorno para a futura API

`app.service_v44.LegalRAG.answer(pergunta, history=historico, on_token=None)` retorna um dicionário serializável em JSON. Campos existentes da V4.3 continuam disponíveis, incluindo `tipo`, `resposta`, `texto_legal`, `explicacao`, `fontes`, `consulta`, `continuacao`, `referencia`, `pendencia`, `avisos`, `validacao`, `citacoes`, `modelo`, `tempos_s`, `interrompida_por_limite`.

Novos campos:
- `versao_contrato`: `4.4`.
- `afirmacoes`: lista de `{fonte_id, evidencia, explicacao, exemplo}` para explicações aprovadas; vazia em transcrição, esclarecimento, chat geral ou rejeição.
- `status_resposta`: `gerada`, `transcricao`, `esclarecimento`, `somente_fontes` ou `interrompida` (geral).

O `history` é fornecido pelo chamador como lista de turnos (ver `chat_v44.py`). O objeto de serviço não mantém um histórico global. Na V5 o backend deve manter o histórico por conversa autenticada, validar permissões e controlar concorrência; não confiar em IDs de sessão enviados sem autenticação. A API HTTP/FastAPI não é alterada neste pacote.

## Limites

Validação textual não é prova de correção semântica. Uma explicação pode citar uma evidência verdadeira e ainda interpretá-la erroneamente, omitir exceções ou depender de legislação posterior. O filtro de alfabetos rejeita caracteres não latinos; não distingue com certeza português, espanhol e inglês. O filtro de exemplos é heurístico, não parecer jurídico. Não use os resultados como aconselhamento definitivo. O PDF STF está atualizado até EC 132/2023. O parser para outras edições e documentos continua genérico; um teste com contrato TXT sintético não certifica outros formatos ou leis. O modelo pode precisar de uma segunda geração e ficar mais lento em algumas consultas.
