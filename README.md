# RAG Jurídico Condicional com Python + Ollama (100% local)

Uma API REST pronta para projetos React, Java/Spring Boot ou Postman. Funciona **sem chave de API e sem cobrança por token**, desde que os modelos sejam executados localmente no Ollama.

## Funcionamento

```text
                 POST /chat {"mensagem":"..."}
                            |
                   Ollama classifica
                      /          \
                    GERAL       JURÍDICO
                      |             |
              Chat normal       Embedding da consulta
                      |             |
                      |       Busca vetorial SQLite
                      |             |
                      |       Trechos PDF/DOCX/TXT/MD
                      |             |
                      |       Chat com contexto + fontes
                      \             /
                       Resposta JSON
```

**Regra principal:** perguntas gerais nunca passam pelo método de busca do banco jurídico, nem criam embeddings. A classificação, porém, depende de um modelo de linguagem e pode errar; valide-a antes de usar em produção.

## Requisitos

- Python 3.10 ou superior.
- [Ollama](https://ollama.com/download) instalado e rodando.
- Espaço em disco para modelos: `qwen2.5:3b` (~1,9 GB) e `nomic-embed-text-v2-moe` (~958 MB), além dos arquivos locais.
- CPU serve; GPU acelera. Sem mensalidade de API, mas há consumo de recursos/energia.

## Instalação (Windows PowerShell)

```powershell
cd rag-juridico-ollama
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Instale Ollama e baixe os modelos **uma vez**:

```powershell
ollama pull qwen2.5:3b
ollama pull nomic-embed-text-v2-moe
```

O Ollama normalmente inicia com o aplicativo; se não estiver rodando, execute `ollama serve` em outro terminal.

Suba a API no diretório do projeto:

```powershell
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Abra `http://127.0.0.1:8000/docs` para testar tudo pelo Swagger.

**Linux/macOS:** ative o virtualenv com `source .venv/bin/activate`. Os demais comandos `python` e `ollama` são os mesmos.

## Alimentar a base jurídica

Envie seus PDFs, DOCX, TXT ou MD usando Swagger em `POST /ingest`, com o campo `arquivo`, ou indexe uma pasta de uma vez:

```powershell
python -m app.ingest docs
```

A pasta `docs` contém apenas um **regulamento fictício** usado para demonstração. **Para responder sobre leis reais, substitua-o por legislação e documentos jurídicos confiáveis, atualizados e relevantes à jurisdição pretendida.**

**Importante:** PDFs escaneados sem camada de texto não funcionam ainda (precisam de OCR). Cada PDF preserva a numeração da página extraída; DOCX/TXT/MD não fornecem página. Se você alterar um arquivo mantendo o nome, ele será reindexado. A mesma versão não é reindexada duas vezes.

## Exemplos de uso

### Chat comum — sem RAG

POST `http://127.0.0.1:8000/chat`

```json
{"mensagem": "Me explica o que é programação orientada a objetos"}
```

Resposta típica (texto varia conforme modelo):

```json
{
  "tipo": "geral",
  "resposta": "Programação orientada a objetos é ...",
  "fontes": []
}
```

### Chat jurídico — com RAG

```json
{"mensagem": "Qual prazo de revisão de contratos segundo os documentos?"}
```

Resposta típica após carregar o `docs/exemplo_ficticio.txt`:

```json
{
  "tipo": "juridico",
  "resposta": "O regulamento de demonstração prevê cinco dias úteis [1].",
  "fontes": [
    {
      "id": 1,
      "arquivo": "exemplo_ficticio.txt",
      "pagina": null,
      "similaridade": 0.73,
      "trecho": "EXEMPLO FICTÍCIO ..."
    }
  ]
}
```

A similaridade é apenas ilustrativa: muda a cada consulta/modelo. **Fonte indexada não é garantia de que a resposta esteja juridicamente correta**; o texto precisa ser revisado.

## Integração com o seu backend Java

`POST http://127.0.0.1:8000/chat` enviando JSON: `{"mensagem":"texto do usuário"}`. Consuma os campos `tipo`, `resposta` e `fontes`. Sua aplicação Java ou React não precisa saber fazer a busca vetorial.

Exemplo com JavaScript:

```javascript
const response = await fetch('http://127.0.0.1:8000/chat', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ mensagem: 'O que diz meu contrato sobre rescisão?' }),
});
if (!response.ok) throw new Error(await response.text());
const data = await response.json();
console.log(data.tipo, data.resposta, data.fontes);
```

## Endpoints

| Método | Rota | Descrição |
|---|---|---|
| GET | `/health` | Estado da API e número de trechos indexados |
| GET | `/documents` | Lista documentos já indexados |
| POST | `/ingest` | Upload de 1 PDF/DOCX/TXT/MD em `multipart/form-data`, campo `arquivo` |
| POST | `/chat` | Pergunta em JSON no campo `mensagem` |

## Configuração

Copie `.env.example` para `.env` se quiser manter uma referência, mas **este projeto lê variáveis de ambiente do sistema, não carrega `.env` automaticamente**. Defina as variáveis no shell (por exemplo: `$env:RAG_DB_PATH="data/minha_base.sqlite3"` no PowerShell).

- `CHAT_MODEL`: modelo conversacional; padrão `qwen2.5:3b`.
- `EMBEDDING_MODEL`: modelo de busca; padrão `nomic-embed-text-v2-moe`.
- `RAG_DB_PATH`: localização do banco SQLite.
- `RAG_TOP_K`: quantos trechos recuperar; padrão 4.
- `RAG_MIN_SCORE`: limiar de similaridade cosseno; padrão 0.30 (ajuste com testes reais).
- `ALLOWED_ORIGINS`: origens permitidas pelo CORS, separadas por vírgula.
- `MAX_FILE_MB`: limite de upload; padrão 10.

**Trocar o modelo de embeddings exige reindexação.** Para começar um índice com outro modelo, use um novo `RAG_DB_PATH` e reenvie os documentos.

## Testes

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Os testes automatizados substituem chamadas reais ao Ollama por um cliente falso e verificam o roteamento, persistência, reindexação e a ausência de busca vetorial para perguntas gerais. Não garantem a qualidade jurídica nem a acurácia do classificador real.

## Segurança e limitações

- **Não exponha esta API diretamente à internet**: a versão de demonstração não tem login/autorização, e upload/consulta de documentos devem ficar atrás de autenticação antes de produção.
- Dados sensíveis permanecem no computador em que o Ollama e o SQLite rodam, mas devem ser protegidos por permissões de arquivo, backup seguro e política de retenção. Confira a configuração do Ollama para evitar qualquer uso de modelos remotos.
- Não existe atualização automática da legislação, verificação de jurisprudência nem consulta a bancos oficiais; somente documentos **indexados** compõem o RAG.
- Prompts maliciosos dentro de documentos são tratados como dados pelo prompt, mas essa proteção não é infalível.
- Busca exaustiva em SQLite atende bases pequenas e médias. Para milhões de trechos, substitua por índice vetorial especializado.
- A API é síncrona, para implementação simples. Em produção, adicione limite de concorrência, timeout, autenticação e monitoramento.
- A resposta não substitui a revisão de profissional jurídico qualificado.
