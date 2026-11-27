# RAG jurídico V4.2 — atualização integrada

Modelo de conversa fixado em `qwen2.5:7b`. Embeddings existentes, SQLite, dependências e contexto de 4096 tokens preservados. Timeout de 300 s. Esta atualização é incremental e usa a ingestão da V3 já instalada. Não substitui nem altera a V4.1.

## Instalar

1. Feche o chat e faça uma cópia de segurança da pasta do projeto e do SQLite.
2. Extraia o ZIP na raiz de `rag-juridico-ollama` (não crie outra pasta de projeto dentro dela).
3. Na venv que você já usa, execute `python chat_v42.py`.
4. Se houver um `chat_v42.py` experimental anterior, substitua-o pelo novo arquivo deste pacote. Nenhum outro arquivo antigo precisa ser substituído.
5. Para retornar à V4.1, execute `python chat_v41.py`.

Não é necessário baixar modelos ou reindexar os documentos. A configuração `app/config.py` deve continuar usando `qwen2.5:7b`. A V4.2 rejeita outro modelo de conversa para respeitar a escolha do projeto.

## O que mudou

- A resposta usa uma única geração jurídica depois da recuperação, não uma segunda chamada para reinterpretar uma resposta pronta. O classificador ainda pode usar sua própria chamada quando a intenção não é resolvida pela memória.
- Em consultas a incisos do caput, o Python mostra exatamente o excerto armazenado no índice, com arquivo, página e seção. O Qwen explica em uma seção separada. Se o fim do inciso não puder ser identificado, o programa sinaliza que o excerto pode ser parcial. A extração de PDF e seus cabeçalhos sintéticos não equivalem a uma edição oficial conferida.
- Em consultas amplas, o Qwen recebe instruções para fazer uma síntese curta sem atribuir números de incisos. Os trechos ficam disponíveis por `/fontes` e no retorno estruturado. Uma solicitação explícita de transcrição mostra os trechos sem geração de explicação; não garante a integralidade de um artigo extenso.
- Os avisos técnicos são mostrados fora do prompt jurídico. A instrução para não apresentar lista exaustiva faz parte do próprio prompt fixo.
- A memória agora preserva a ocorrência do artigo (chunk inicial), documento, página e inciso; também guarda opções pendentes. `sim`/`isso` só confirma uma sugestão única explícita; se houver várias, escolha pelo número ou pela página. Mudanças de assunto não carregam o contexto jurídico para a geração geral.
- O resultado inclui aviso quando o Ollama informa `done_reason=length`, e verifica IDs, presença textual dos artigos/incisos e aspas que não coincidem com os excertos. A validação é textual, não semântica: não comprova que cada afirmação seja verdadeira, nem corrige automaticamente uma resposta que já foi exibida em streaming. A qualidade dos exemplos continua dependente do modelo.

## Constituição e ADCT no mesmo PDF

O índice antigo armazena página e número do artigo, mas não distingue formalmente o corpo da Constituição e o ADCT (Ato das Disposições Constitucionais Transitórias). Portanto, a V4.2 **não adivinha** o diploma pelo score da busca. Sem um cadastro, se houver ocorrências repetidas, mostra opções numeradas. É possível escolher uma página conferida; isso não comprova automaticamente o diploma.

Para evitar pedir a escolha toda vez:

1. Abra `docs/cf.pdf` em seu leitor de PDF.
2. Localize o começo e o fim do ADCT. Use a numeração física do leitor (1 = primeira página do arquivo), não o número impresso na folha.
3. No chat, execute `/adct "cf.pdf" INICIO FIM`, substituindo INICIO e FIM pelos dois números reais conferidos. **Não copie valores de exemplos dos testes.**
4. Use `/normas` para verificar o cadastro. A memória da sessão é limpa ao cadastrar.

O programa grava um arquivo JSON separado ao lado do SQLite, com o nome `<nome-do-banco>.normas_v42.json` e o SHA-256 do documento. Não altera as tabelas ou embeddings. Se o documento for substituído por outro hash, o cadastro antigo não será utilizado. O cadastro assume que as páginas anteriores ao início do ADCT correspondem ao corpo permanente, e exclui páginas posteriores ao fim do ADCT das duas categorias. Não use essa regra em compilações que tenham outros diplomas misturados antes do ADCT ou em que ambos comecem na mesma página; nesses casos, use PDFs separados ou selecione a ocorrência manualmente. A conferência das fronteiras é responsabilidade de quem cadastra o PDF. Um grupo de trechos que cruza fronteiras não é automaticamente atribuído a uma norma.

## Roteiro para validar no Ollama real

Antes de cadastrar os limites (se existir mais de uma ocorrência, escolha a página conferida):

```
Quais direitos individuais estão previstos no artigo 5º da Constituição?
/memoria
E o inciso II?
/fontes
Pode explicar melhor?
Me dê um exemplo
E o inciso III?
E o artigo 6º?
```

Em caso de ambiguidade, informe `1`, `2`, `a primeira` ou `página N`, conforme as opções reais e a norma que você verificou. Depois de cadastrar o ADCT, teste `Artigo 6º da Constituição Federal` e `Artigo 6º do ADCT` e confirme as páginas diferentes.

Em seguida:

```
Como faço um for em Java?
/memoria
E o inciso II?
Isso
/fontes
Transcreva o inciso II do artigo 5º da Constituição Federal
```

A pergunta de Java não deve usar o banco jurídico; a pergunta de inciso sem referência ativa pede esclarecimento e oferece explicitamente uma sugestão que pode ser confirmada ou rejeitada. Confira se o texto do inciso bate com `/fontes`. A última consulta deve mostrar o texto recuperado sem chamada de geração jurídica (a classificação ainda pode ser chamada).

## Testes automatizados

Na raiz do projeto com suas dependências instaladas:

```
python -m unittest discover -s tests -p test_v42.py -v
```

São 15 testes com SQLite temporário e cliente Ollama simulado. Na preparação do pacote, o ambiente não tinha a V3 real nem o pacote Ollama, então os testes foram executados com um adaptador mínimo de teste para essas interfaces, além da compilação dos quatro arquivos Python. O adaptador de preparação não é necessário no seu projeto e não foi incluído no pacote. Ainda não foi validado o PDF real nem a geração pelo Qwen real.

## Integração posterior com Java/Spring Boot

`app.service_v42.LegalRAG.answer(question, history=..., on_token=...)` continua compatível com a assinatura de V4.1 e fornece campos adicionais (`texto_legal`, `explicacao`, `pendencia`, `intencao`, `interrompida_por_limite`, `modelo`). O histórico deve ser mantido pelo chamador e deve incluir `pendencia`, `referencia`, `consulta`, `pergunta`, `resposta` e `tipo` de cada turno. Não compartilhe históricos entre usuários. Esta atualização não modifica o servidor FastAPI existente; sua adaptação para V4.2 é uma etapa posterior. O callback de streaming é síncrono e os avisos finais chegam no retorno do método.
