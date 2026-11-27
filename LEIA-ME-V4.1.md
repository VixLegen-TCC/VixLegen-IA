# RAG jurídico local — V4.1

Atualização incremental da V4, sem sobrescrever a V3 ou V4, sem alterar SQLite, embeddings ou modelos. Requer o projeto existente funcionando, Python 3.10+ e o ambiente virtual ativo. Mantém o modelo de conversa definido em `app/config.py` (recomendado: `qwen2.5:7b`), contexto 4096 e timeout de 300 s.

## Instalação

1. Saia do chat (`/sair`) e feche o servidor FastAPI, se estiver aberto.
2. Faça backup do projeto e do banco.
3. Extraia este ZIP **na raiz de `rag-juridico-ollama`**, preservando as pastas:

```text
rag-juridico-ollama/
  app/
    memory_v41.py
    retrieval_v41.py
    service_v41.py
  tests/
    test_v41.py
  chat_v41.py
  LEIA-ME-V4.1.md
```

4. Execute `python chat_v41.py`. Não precisa reindexar nem baixar outros modelos.
5. Para voltar à V4: `python chat_v4.py`. A V4.1 usa a base e a ingestão da V3, sem alterar os arquivos existentes.

## O que mudou

- A memória recebe o arquivo, o artigo, a página e o inciso de uma consulta direta com fontes compatíveis. Não usa respostas anteriores como prova jurídica.
- Perguntas complementares curtas reconhecidas por regras (por exemplo, `E o inciso II?`, `Pode explicar melhor?`, `Me dê um exemplo`, `E o artigo 6º?`) são contextualizadas antes do roteador do Qwen, sem depender da reformulação do modelo. A troca de artigo mantém o arquivo, mas não força a página anterior. Uma consulta ao mesmo artigo preserva a página como âncora da ocorrência.
- Inciso isolado sem referência ativa pede esclarecimento em vez de buscar a base inteira. Uma nova pergunta com artigo explícito conserva o texto original. Se uma pergunta cita outra norma, não herda o artigo anterior automaticamente.
- Após uma resposta geral ou uma resposta sem referência recuperada, a referência deixa de estar ativa. O histórico da conversa ainda pode ser usado pelo roteador para outras perguntas complementares.
- A busca por inciso do caput seleciona um excerto literal a partir de seu marcador e tenta encerrar no marcador seguinte; não envia automaticamente os incisos vizinhos. Aceita números romanos ou arábicos na pergunta. A seleção é heurística e pode ser parcial. Pedidos explícitos de incisos dentro de parágrafos recebem um aviso de limitação, em vez de serem confundidos com incisos do caput.
- O verificador de IDs da V4 continua. Uma checagem adicional avisa quando a resposta menciona um número de artigo que não aparece explicitamente nos trechos ou metadados fornecidos. Isso não valida a correção de cada afirmação nem de cada citação.
- Streaming, medição de tempo, busca híbrida, reranking e ingestão foram preservados.

## Teste manual (na mesma conversa)

```text
Quais direitos individuais estão previstos no artigo 5º da Constituição?
/memoria
E o inciso II?
/fontes
Pode explicar melhor?
Me dê um exemplo
E o inciso III?
E o artigo 6º?
Como faço um for em Java?
/memoria
E o inciso II?
/limpar
```

Confira se, após a primeira pergunta, `/memoria` mostra `arquivo: cf.pdf`, `artigo: 5` e a página selecionada. No segundo pedido jurídico, a consulta deve incluir o artigo 5, cf.pdf, inciso II e a página da ocorrência. O trecho deve conter o inciso solicitado (a redação pode estar incompleta no PDF extraído). `/fontes` permite conferir o excerto exato. Depois de Java, `/memoria` deve informar que não há referência jurídica ativa; a próxima pergunta por inciso isolado deve pedir o artigo e a norma. O texto das respostas depende do Ollama e dos dados indexados.

## API / integração Java (opcional)

O FastAPI existente permanece intacto. `from app.service_v41 import LegalRAG` dá acesso à interface `answer(question, history=None, on_token=None)`, compatível com os campos anteriores `tipo`, `resposta`, `fontes`, e com o novo campo `referencia`. Para preservar a memória estruturada no backend, armazene o resultado por sessão e devolva ao próximo `answer` um histórico com itens contendo `pergunta`, `resposta`, `tipo`, `consulta` e `referencia`. Não misture sessões. Não há endpoint HTTP de streaming novo neste pacote. Ao adaptar o endpoint existente, valide os modelos de entrada/saída antes de integrar ao Spring Boot. A memória do terminal só dura a sessão atual.

## Testes automatizados

Na raiz do projeto com o ambiente virtual ativo:

```powershell
python -m unittest discover -s tests -p test_v41.py -v
```

Foram executados 18 testes locais com SQLite temporário, embeddings, respostas do modelo e interfaces V3 simulados. Todos passaram. Os arquivos originais da V4 estavam disponíveis, mas a V3 instalada no seu computador e o Ollama real não foram executados no ambiente de teste. Nenhum teste usou o seu PDF real. O teste com roteador propositalmente incorreto confirma que as continuidades reconhecidas não dependem dele.

## Limites

A estrutura do índice V3 ainda contém texto achatado, marcadores heurísticos e possíveis artigos repetidos. O agrupamento contíguo e a identificação por página não garantem distinguir todas as versões/ADCT ou reconstruir dispositivos partidos em páginas. A busca por inciso não reconstrói texto faltante e não garante localizar alíneas, parágrafos ou todos os formatos de numeração. Quando o limite final do inciso não é visível, o prompt recebe um aviso de possível truncamento. O roteador continua sendo usado para novas perguntas e continuidades não reconhecidas pelas regras. As citações e a fidelidade semântica continuam exigindo conferência humana, especialmente porque o streaming mostra o texto antes da verificação. Não use o resultado como parecer jurídico definitivo.
