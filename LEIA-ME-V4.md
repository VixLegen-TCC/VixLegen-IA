# RAG jurídico local — V4 (atualização incremental)

Requisitos: projeto V3 funcionando, Python 3.10+, ambiente virtual e Ollama já configurados. A V4 usa o modelo e o banco definidos em `app/config.py`. Recomendado: qwen2.5:7b e os mesmos embeddings da V3. Contexto de 4096 e timeout de 300 segundos. Não instale novamente o Ollama, nem baixe modelos se já estiverem disponíveis.

## Aplicação

1. Saia do chat e feche o servidor, se estiver aberto. Faça backup do projeto e do SQLite.
2. Extraia o ZIP dentro da raiz `rag-juridico-ollama` (a mesma pasta que contém `chat.py`). O ZIP acrescenta `app/service_v4.py`, `app/retrieval_v4.py`, `chat_v4.py` e `tests/test_v4.py`. Não substitui os arquivos da V3, não inclui o banco e não altera a configuração.
3. Com o ambiente virtual ativo, rode `python chat_v4.py`.
4. Rode `/docs` para conferir seus documentos. Não precisa reindexar o banco V3 com metadados `section` e `chunk_no`.
5. Para retornar à V3, execute `python chat.py`.

## Comandos

- `/add "docs/cf.pdf"`: indexa um arquivo usando a ingestão existente da V3.
- `/docs`: mostra os documentos.
- `/fontes`: exibe os trechos completos da última resposta jurídica.
- `/limpar`: limpa o histórico da sessão e as últimas fontes, não o banco.
- `/ajuda`, `/sair`.

## Testes manuais sugeridos

1. `Olá` (geral, sem consulta documental).
2. `O que são direitos civis?` (jurídico, observe seleção de fontes e referências).
3. `Quais direitos individuais estão previstos no artigo 5º da Constituição?`
4. `E o inciso II?` (continuação, observe a consulta contextualizada).
5. `/fontes` (compare os trechos com o texto da resposta).
6. `Quais direitos sociais estão previstos no artigo 6º da Constituição?`
7. `Como faço um for em Java?` (mudança de assunto, não usa a base jurídica).
8. `/limpar` (limpa a memória do terminal).

Se houver artigos com o mesmo número, o sistema procura a norma pelo nome do arquivo ou aliases de CF, CC, CP, CPC, CPP e CLT. Se houver ambiguidade, informe o arquivo (ex.: `artigo 5º de cf.pdf`) ou página física do PDF (ex.: `artigo 6º de cf.pdf página 20`). Ocorrências separadas no mesmo arquivo não são misturadas. Quando uma é claramente superior pelo score, é selecionada com aviso; caso contrário, pede confirmação. Consultas diretas de múltiplos artigos devem ser separadas. Incisos são identificados por marcadores textuais, não por metadados estruturados. O PDF pode exigir melhorias futuras na segmentação, especialmente para ADCT, apêndices, cabeçalhos e artigos que atravessam páginas.

## API / Java (opcional)

A V4 preserva `LegalRAG.answer(question)` e os campos `tipo`, `resposta` e `fontes`, acrescentando `consulta`, `continuacao`, `avisos`, `citacoes` e `tempos_s`. A ingestão e configuração são herdadas da V3. O FastAPI atual **não foi alterado**: para adotar V4 na API existente, altere o import de `LegalRAG` de `app.service` para `app.service_v4` (ou import relativo equivalente), teste as rotas e confira os modelos de resposta antes de integrar. Não há endpoint HTTP de streaming nem gerenciamento de sessão no servidor neste pacote. `answer(question, history=[...])` recebe histórico explícito de cada sessão: cada item contém `pergunta`, `resposta`, `tipo`. O callback opcional `on_token` recebe fragmentos em tempo real. Não compartilhe histórico entre usuários.

## Limites e validação

- Reranking heurístico local (peso semântico maior, corte relativo e deduplicação), sem modelo adicional. Requer calibração no corpus real.
- Busca direta em SQLite em modo somente leitura para artigos, usando metadados existentes; não garante identificação correta da norma nem extração integral do artigo.
- Contexto 4096 com orçamento aproximado de caracteres; artigos longos são parciais. Uma resposta jurídica não pode ser tratada como exaustiva nem como orientação profissional definitiva.
- O verificador só confere se IDs citados existem nas fontes entregues. Não verifica se cada afirmação é sustentada, nem a correção dos incisos ou capítulos. No streaming, o aviso sai após a geração.
- Histórico curto na memória RAM do terminal, não persistente. Roteamento e reformulação dependem do modelo; perguntas complementares podem ser interpretadas incorretamente.
- Testes locais executados com SQLite temporário, embeddings e respostas simulados, e uma interface V3 simulada porque os arquivos originais não estavam disponíveis no ambiente. Não houve execução real do Ollama nem do PDF do usuário. Para rodar os testes sobre a sua V3 instalada: `python -m unittest discover -s tests -p test_v4.py -v`.
