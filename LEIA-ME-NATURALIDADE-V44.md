# V4.4 — ajuste de naturalidade e exemplos (antes da V5)

## Instalação
Pré-requisito: V4.3 e V4.4 já instaladas. Feche o chat, faça backup de `app/service_v44.py` e `app/validation_v44.py`, extraia o ZIP na raiz de `rag-juridico-ollama` e aceite substituir os dois arquivos. O teste `tests/test_v44.py` também é a versão atualizada da regressão anterior. Rode `python chat_v44.py` com o ambiente virtual ativo. Não altere o banco `data/juridico_v43.sqlite3` nem reindexe. O pacote inclui as correções anteriores de JSON Schema e de ordinais.

## Mudanças
- Prompt didático: significado, finalidade, condições e exemplo concreto quando solicitado. Não força comprimento se as fontes forem insuficientes.
- Temperatura: roteamento 0.0, explicação 0.15, exemplo 0.3, geral 0.4; contexto 4096; geração jurídica até 850 tokens, geral até 1024. Modelo fixo qwen2.5:7b. Embeddings e índice inalterados.
- Até cinco itens no JSON multifuente, 420 palavras no conjunto; limites por item 1600 caracteres de explicação e 1200 de exemplo. O limite de tokens pode ser atingido antes desses limites.
- A proporção lexical baixa não bloqueia por si só. A explicação jurídica comum ainda precisa de alguma âncora lexical quando contém termos relevantes. Em pedido de exemplo, ausência ou baixa proporção de âncoras gera aviso e campo `ancora_lexical_fraca`; não é erro automático.
- Exemplo marcado como hipotético e separado da explicação citada; a fonte não prova o cenário fictício. Continuam os controles de formato, IDs, números de dispositivos, alfabetos não latinos, aspas e repetição. Conclusões categóricas detectadas por padrões textuais continuam bloqueadas. Isso não constitui verificação de pertinência, idioma ou correção jurídica integral.
- A segunda tentativa solicita corrigir o erro sem obrigar a encurtar. Caso ambas falhem, permanece o fallback somente com fontes. O contrato 4.4 foi preservado e ganha um campo opcional dentro das afirmações.

## Teste manual (Ollama real)
1. O que estabelece o artigo 5º da Constituição Federal?
2. E o inciso II?
3. Me dê um exemplo
4. Pode explicar melhor?
5. Transcreva o artigo 6º da Constituição Federal
6. Como faço um for em Java?
7. Me dê um exemplo

Verifique qualidade, continuidade, fontes e tempo. O artigo 5º ainda utiliza seleção parcial de até oito unidades; esta atualização não muda o recuperador. A edição da CF indexada é de 2024, atualizada até EC 132/2023.

## Testes automatizados
No ambiente de desenvolvimento, 60 testes passaram, com SQLite temporário, Ollama/configuração/base legada simulados e verificações de extração do PDF real. Veja `resultado-testes.txt`. Para executar no seu projeto completo: `python -m unittest discover -s tests -p "test_v44*.py"`. Os testes opcionais de PDF real exigem `$env:RAG_TEST_PDF = "docs/cf.pdf"` no PowerShell. Não houve execução do modelo Qwen real neste ambiente. Os resultados de geração dependem dele; o ajuste pode aumentar a latência.
