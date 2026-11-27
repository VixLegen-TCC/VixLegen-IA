# V4.4 — ajuste final de paráfrases

Instalação: com o chat fechado, faça backup de app/service_v44.py e app/validation_v44.py. Extraia o ZIP na raiz do projeto, substituindo esses dois arquivos e os testes correspondentes. Execute `python chat_v44.py` no ambiente virtual habitual. Não reindexe: usa data/juridico_v43.sqlite3 e o mesmo Qwen qwen2.5:7b, Nomic e contexto 4096. Temperaturas e limites da atualização de naturalidade mantidos.

## Mudanças
- Para consulta exata que retorna uma única unidade jurídica, a ausência de sobreposição lexical passa a ser diagnóstica, não impeditiva. Para exemplos, mantém-se a flexibilização anterior. Consultas multifuente e conceituais comuns mantêm a restrição anterior.
- Se a âncora for fraca, a resposta é explicitamente rotulada como interpretação não verificada, com aviso e `validacao=estrutura_validada_ancora_fraca`. `status_resposta=gerada` apenas indica que texto foi gerado; não significa correção jurídica. Nenhuma validação semântica é realizada. Uma interpretação irrelevante ou errada ainda pode passar; não use a saída como parecer jurídico.
- O prompt pede preservar sujeito, objeto, condições e exceções e não combinar afirmações de fontes diferentes. Isso não garante correção factual. Os controles de estrutura, IDs, numeração, truncamento, caracteres não latinos, repetição e outros padrões permanecem. A seleção de oito excertos permanece inalterada.

## Teste manual
1. O que estabelece o artigo 5º da Constituição Federal?
2. E o inciso II?
3. Me dê um exemplo
4. Pode explicar melhor?

Faça os testes em sequência, sem mudar de assunto. Confira a explicação e o exemplo em português e a ligação ao inciso II. Se houver falha, envie o log com os avisos. O PDF indexado é a edição STF 2024 até EC 132/2023, não necessariamente vigente hoje.

## Testes automatizados
69 testes executados com SQLite temporário, PDF real e Ollama/configuração/base legada simulados. Veja resultado-testes.txt. Não houve execução do Qwen real. Para rodar no projeto completo: `python -m unittest discover -s tests -p "test_v44*.py"`. Para incluir o PDF real: `$env:RAG_TEST_PDF = "docs/cf.pdf"` antes de executar. O novo arquivo de testes acrescenta nove casos de regressão.
