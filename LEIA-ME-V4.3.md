# RAG jurídico V4.3 — índice hierárquico e validação

## Instalação (Windows)

1. Encerre o chat anterior. Faça uma cópia do projeto e do banco atual.
2. Extraia este ZIP na raiz de `rag-juridico-ollama`, **sobre a V4.2 definitiva**. Não substitui os arquivos V4.2 nem modifica seu `config.py`. Se o chat V4.3 já existir, substitua-o.
3. Na pasta do projeto, com a `.venv` ativa e o Ollama aberto, execute `python chat_v43.py`.
4. Reindexe `docs/cf.pdf` com `/add "docs/cf.pdf"`. Reindexe outros documentos individualmente, caso existam. **Não copie o banco anterior para o novo nome.** O banco novo é derivado do caminho em `Settings.db_path`, acrescentando `_v43.sqlite3` ao radical (ex.: `data/juridico_v43.sqlite3`).
5. Execute `/docs` e `/normas`. O PDF fornecido (STF, 2024, EC 132/2023) deve exibir CF e ADCT automaticamente. O cadastro `/adct` da V4.2 não é necessário nem usado na V4.3.

Não há novos modelos nem dependências obrigatórias: continua usando `qwen2.5:7b`, `nomic-embed-text-v2-moe`, pypdf e python-docx. Se o aviso de CFF ocorrer, `pip install fonttools` é uma opção para melhorar a extração, não uma exigência do programa.

O chat V4.2 continua disponível com `python chat_v42.py`, usando seu banco anterior. O FastAPI atual ainda não foi alterado.

## Funcionamento

- A hierarquia do índice registra arquivo, diploma, artigo, ocorrência, parágrafo, inciso, alínea, título/capítulo quando reconhecidos, página física inicial e final e texto normalizado. O artigo atravessa páginas. O perfil específico usa SHA-256 da edição fornecida; remove sumário, cabeçalhos, rodapés e assinaturas. CF: preâmbulo e artigos; ADCT: páginas 214–279. A edição é de 2024 e não contempla necessariamente emendas posteriores.
- No PDF conferido, o parser reconheceu 3.330 unidades, 260 ocorrências de artigos da CF e 138 do ADCT, sem duplicação de número dentro de cada diploma; verificou os 79 incisos do Art. 5º. O total pode variar com a versão do extrator. Isso não é uma certificação de todos os dispositivos.
- Outros PDFs, DOCX, TXT e MD usam um parser genérico de marcadores. O ADCT pode ser reconhecido por título exato. Fora do perfil conferido, a identificação do diploma, de cabeçalhos e dispositivos é heurística e pode ficar incompleta. Consulte pelo nome do arquivo e confirme as páginas; a V4.3 não adivinha o diploma de uma edição diferente. PDFs de imagem exigem OCR prévio.
- Consultas por dispositivo explícito usam SQL, sem embeddings da pergunta. A busca conceitual usa embeddings e ranking híbrido. O índice novo gera embeddings de subtrechos, mantendo unidades maiores completas para a consulta textual. É mais granular, portanto a primeira indexação pode demorar mais.
- `Transcreva ...` retorna o texto extraído sem geração. Em uma consulta a artigo, Python exibe unidades do documento; em artigos longos, mostra no máximo oito unidades para explicação, com aviso de seleção parcial. Para ver todas, peça a transcrição integral. O texto é normalizado (espaços, quebras de linha, alguns hifens e números romanos), e não equivale a edição oficial conferida palavra a palavra.
- A explicação jurídica é gerada em buffer, validada antes de exibir e refeita no máximo uma vez quando falha. O chat geral continua com streaming. O texto documental pode aparecer imediatamente. A validação verifica IDs, referências textuais, citações literais simples, repetição e limite; **não garante correção jurídica ou sustentação semântica**. Se ambas as tentativas falharem, entrega apenas os excertos e aviso. A regra para referências numeradas a outras normas é conservadora e pode rejeitar uma explicação correta. A explicação poderá usar parte dos excertos, conforme orçamento de contexto.
- A memória usa o histórico do chamador, sem estado global. Continuação curta de pergunta geral mantém o histórico geral recente e pula o roteamento. Continuação jurídica preserva artigo e ocorrência; uma busca frustrada pode manter a última referência válida. Uma pergunta jurídica sem referência solicita esclarecimento, em vez de pressupor um artigo. Escolhas ambíguas aceitam número, página ou confirmação quando há só uma opção. Não há memória permanente nesta versão.

## Testes sugeridos

Depois de indexar:

1. `O que estabelece o artigo 5º da Constituição Federal?`
2. `E o inciso II?`
3. `Me dê um exemplo`
4. `E o inciso LXXIX?`
5. `E o parágrafo 2?`
6. `Transcreva o artigo 6º da Constituição Federal` — deve exibir alimentação e parágrafo único.
7. `O que estabelece o artigo 5º do ADCT?` — deve consultar páginas 214–215, não a p. 14.
8. `Como faço um for em Java?`
9. `Pode explicar melhor?`
10. `Me dê um exemplo`
11. `/memoria` — não deve mostrar referência jurídica ativa.
12. `E o inciso II?` — deve solicitar artigo e norma.

## Testes automatizados

Com a venv ativa:

```powershell
$env:RAG_TEST_PDF = "docs/cf.pdf"
python -m unittest discover -s tests -p test_v43.py -v
```

Ollama simulado nos testes de integração. A extração real usa pypdf; o teste do PDF só é executado quando `RAG_TEST_PDF` está definido. Os testes não medem velocidade, qualidade dos embeddings ou respostas do modelo real. A API futura pode consumir `app.service_v43.LegalRAG.answer(question, history=..., on_token=...)` e persistir `referencia`, `pendencia`, `consulta`, `resposta`, `tipo` por sessão. Não exponha o Ollama à internet. A integração FastAPI/Spring Boot é uma etapa posterior.
