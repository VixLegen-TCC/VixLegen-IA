# RAG jurídico V5 — API REST local

Camada HTTP para a **V4.4 com o último ajuste de paráfrase**. Não altera o motor, o chat de terminal, o índice V4.3 ou os modelos. Requer o projeto V4.4 atualizado (em especial `app/service_v44.py` e `app/validation_v44.py` do `ajuste-parafrase-rag-v4.4.zip`).

## 1. Instalação no Windows

1. Faça backup da pasta do projeto e de `data/juridico_v43.sqlite3`, com os serviços fechados.
2. Extraia este ZIP na raiz `C:\Users\USER\Documents\Ollama\rag-juridico-ollama`. Não extraia em uma subpasta adicional.
3. Abra PowerShell na raiz e ative o ambiente virtual existente, se ainda não estiver ativo. Para o ambiente da pasta pai: `..\.venv\Scripts\Activate.ps1`.
4. Execute:

```powershell
python -m pip install -r requirements-v5.txt
python -m unittest discover -s tests -p test_v5.py -v
```

5. Deixe o Ollama funcionando. Não execute `ollama serve` novamente se já estiver aberto. Confira `ollama list`.
6. Inicie a API (na raiz do projeto, com o venv ativo):

```powershell
python -m uvicorn app.api_v5:app --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers
```

Ou use `.\iniciar-api-v5.ps1` se sua política de execução permitir. Não é preciso iniciar `chat_v44.py`. Evite rodar o chat antigo e a API simultaneamente; o limite de concorrência da V5 não controla outros processos. Se a porta 8000 estiver ocupada por uma API antiga, encerre-a ou ajuste a porta.

Abra `http://127.0.0.1:8000/docs`. A documentação Swagger padrão do FastAPI busca JS/CSS de CDN; sem internet, o Swagger pode não carregar. A API, os modelos já instalados e o índice funcionam offline; `http://127.0.0.1:8000/openapi.json` e as chamadas PowerShell continuam disponíveis. Incluímos também `openapi-v5.json` como referência estática para o Java.

## 2. Primeiras chamadas

Em outro PowerShell, ainda na raiz:

```powershell
$base = 'http://127.0.0.1:8000'
Invoke-RestMethod "$base/health"
Invoke-RestMethod "$base/documents"
$s = Invoke-RestMethod -Method Post -Uri "$base/sessions"
$s
$body = @{ conversa_id = $s.conversa_id; mensagem = 'O que estabelece o artigo 5º da Constituição Federal?' } | ConvertTo-Json
$r = Invoke-RestMethod -Method Post -Uri "$base/chat" -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($body))
$r.resposta
$r.fontes
$r.avisos
$body = @{ conversa_id = $s.conversa_id; mensagem = 'E o inciso II?' } | ConvertTo-Json
$r = Invoke-RestMethod -Method Post -Uri "$base/chat" -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($body))
$r.resposta
```

O mesmo UUID é necessário para todas as mensagens da mesma conversa. Para outra conversa, crie outra sessão.

## 3. Endpoints

| Método | URL | Finalidade |
|---|---|---|
| GET | /health | Verifica banco, Ollama e modelos; informa ocupação |
| POST | /sessions | Cria sessão (201) |
| GET | /sessions/{conversa_id} | Metadados da sessão |
| POST | /sessions/{conversa_id}/reset | Limpa memória, mantém UUID |
| DELETE | /sessions/{conversa_id} | Encerra sessão (204) |
| POST | /chat | Resposta JSON completa |
| POST | /chat/stream | Eventos SSE |
| GET | /documents | Documentos indexados |
| GET | /normas | Diplomas e unidades |
| POST | /ingest | Envia arquivo multipart, campo `arquivo` |

Upload: PDF, DOCX, TXT, MD, até 10 MiB (ou limite menor definido no config). Envie apenas documentos confiáveis. Reindexar o mesmo nome com conteúdo alterado substitui esse documento no índice, como na V4.4. Uma ingestão que modifica o índice limpa o histórico de todas as sessões para evitar referências antigas. Um arquivo idêntico não limpa a memória. Não envie documentos privados de usuários diferentes para a mesma base compartilhada.

## 4. Contrato para Spring Boot

Entrada de `/chat` e `/chat/stream`:

```json
{"conversa_id":"UUID retornado por POST /sessions","mensagem":"E o inciso II?"}
```

`/chat` retorna todos os campos da V4.4, mais `conversa_id`, `requisicao_id` e `versao_api` ("5.0"). `versao_contrato` continua "4.4". Campos relevantes:

- `resposta`: resposta integral pronta para mostrar.
- `texto_legal`: excertos específicos (pode ser vazio em consulta conceitual).
- `explicacao`, `afirmacoes`: conteúdo gerado, separado dos excertos.
- `fontes`: IDs, arquivo, páginas físicas, diploma, dispositivo, trecho, indicador de citação; métricas podem ser nulas na busca direta.
- `referencia`, `pendencia`: estado/contexto jurídico; uma pendência pode solicitar escolha numérica.
- `tipo`, `validacao`, `status_resposta`, `citacoes`, `avisos`, `interrompida_por_limite`.
- `tempos_s`: duração das etapas medida no motor, não inclui toda a latência HTTP.

`status_resposta` pode ser `gerada`, `transcricao`, `somente_fontes`, `esclarecimento`, `interrompida`. HTTP 200 não equivale a uma explicação validada semanticamente. Mostre avisos e não declare interpretação jurídica comprovada. `citacoes.verificacao_semantica` continua falso. O PDF atual é a edição de 2024 até EC 132/2023, não uma garantia de legislação atual.

### SSE

`POST /chat/stream` tem a mesma entrada JSON. Exemplo PowerShell (use `curl.exe`, não o alias do PowerShell):

```powershell
$file = [IO.Path]::GetTempFileName()
try {
    $body = @{ conversa_id = $s.conversa_id; mensagem = 'Me dê um exemplo' } | ConvertTo-Json -Compress
    [IO.File]::WriteAllText($file, $body, [Text.UTF8Encoding]::new($false))
    curl.exe -N -H 'Content-Type: application/json' --data-binary "@$file" "$base/chat/stream"
} finally { Remove-Item $file -ErrorAction SilentlyContinue }
```

Cada evento contém uma linha `event:` e uma linha `data:` com JSON UTF-8:

- `inicio`: UUID da sessão e da requisição.
- `delta`: `{"texto":"..."}`; concatene os fragmentos na visualização provisória.
- `resultado`: objeto completo idêntico ao contrato de `/chat`. **Substitua** o texto provisório por `resultado.resposta`, não concatene novamente. Algumas respostas diretas não emitem deltas.
- `erro`: falha durante processamento, com `codigo`, `mensagem`, `status` e ID da requisição. Depois do início do SSE, o status HTTP já é 200; trate o evento.
- Comentários `: heartbeat` mantêm a conexão viva enquanto não chegam dados.

O chat geral pode transmitir tokens do Ollama. O texto jurídico recuperado pode aparecer imediatamente; a explicação só é emitida depois da validação V4.4. Não é token a token nessa parte. Desconexão solicita cancelamento no próximo callback; chamadas bloqueantes do Ollama podem continuar até retornar, e a memória pode já ter sido gravada se a resposta terminou antes da desconexão. Só salve a resposta definitiva no Java após `resultado`. O navegador não deve chamar a API Python diretamente; o Spring Boot repassa SSE ao site.

## 5. Sessões, concorrência, segurança

- A API utiliza RAM para histórico (até 6 turnos por conversa), 100 sessões, 3600 segundos de inatividade; expiração acontece na próxima operação de sessão. Reiniciar a API apaga a memória, não o índice.
- Uma geração **ou** ingestão por vez. Se ocupada, HTTP 429 com `Retry-After: 2`; não é uma fila. O Java deve tratar esse estado sem disparar novas requisições simultâneas. Uma sessão em uso não pode ser resetada ou removida (409).
- `404`: sessão expirada/inexistente; crie outra. `422`: entrada inválida. `413`: limite de upload/corpo. `415`: extensão não suportada. `503`: Ollama/modelos indisponíveis. `500`: erro interno sanitizado.
- `/health` retorna 503 se os modelos não aparecem em `/api/tags`; base vazia é sinalizada separadamente. A verificação não faz inferência nem prova que a geração irá funcionar.
- Um worker Uvicorn somente. Sem `--reload` para o uso normal. Sem CORS para sites de terceiros. Host permitido: `127.0.0.1` e `localhost`. Não exponha porta 8000 nem Ollama na rede/internet.
- Sem chave por padrão para teste local. Para integração com Java, configure antes de iniciar a API:

```powershell
$env:RAG_API_KEY = 'substitua-por-uma-chave-longa-aleatoria'
python -m uvicorn app.api_v5:app --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers
```

No Swagger, botão **Authorize**, informe a chave. No Java, envie `X-API-Key` em todas as chamadas à API. Nos testes PowerShell use `-Headers @{ 'X-API-Key' = $env:RAG_API_KEY }` (em outro terminal, defina a mesma variável). Nunca coloque a chave no frontend nem no Git. O OpenAPI/Swagger permanece visível localmente. Não é autenticação de usuários; na V6 o Spring deve verificar o usuário e a propriedade da conversa antes de usar o UUID, e persistir as conversas no banco principal. A chave não protege de todos os processos locais e não transforma esta API em serviço público seguro.

## 6. Testes e limitações

Novos testes usam HTTP via FastAPI TestClient, SQLite temporário e o motor V4.4 real com cliente Ollama simulado. Não fazem download de modelos nem modificam a base do projeto. Execute `python -m unittest discover -s tests -p test_v5.py -v`.

O pacote adiciona somente arquivos novos, não substitui `service_v44.py`. Não reindexe o CF se `/documents` já mostra 3330 unidades. A qualidade do Qwen, a capacidade da GPU e o comportamento de streaming no Windows ainda precisam de teste no seu PC. O timeout de 300 s do motor é por chamada Ollama; uma requisição HTTP com roteamento e nova tentativa pode exceder esse tempo. Não use um timeout HTTP curto na integração Java. O histórico permanente, autenticação de usuários e frontend são tarefas das V6/V7.
