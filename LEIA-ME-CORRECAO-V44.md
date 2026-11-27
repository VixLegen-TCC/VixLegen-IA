# Correção pontual da V4.4 (4.4.1)

Requer a V4.4 instalada. Feche o chat, faça backup de `app/service_v44.py`, `app/validation_v44.py` e `tests/test_v44.py`, e extraia o ZIP na raiz de `rag-juridico-ollama`, substituindo esses arquivos. Continue executando `python chat_v44.py`. Não reindexe: continua o mesmo `data/juridico_v43.sqlite3` e o mesmo `qwen2.5:7b` com contexto de 4096.

## Correções

- `format` recebe um JSON Schema do Ollama, não apenas a string `json`. Se o cliente/servidor rejeitar explicitamente o formato, usa JSON simples e avisa. Timeouts e falhas de conexão não são escondidos.
- Uma única fonte: o Qwen retorna apenas `explicacao` e `exemplo`. O Python atribui o ID. Várias fontes: retorna até três itens com `fonte`, `explicacao`, `exemplo`.
- O Qwen não precisa copiar um fragmento literal. O Python associa o excerto recuperado ao item (campo `evidencia`, com `evidencia_origem=excerto_associado_pelo_python`). Isso não comprova que a afirmação decorre semanticamente do excerto. O contrato 4.4 permanece compatível e `verificacao_semantica` continua false.
- O filtro de caracteres aceita `º` e `ª`, antes classificados incorretamente como alfabeto não latino. Caracteres chineses continuam rejeitados. O filtro não é detector completo de português.
- Menções numéricas explícitas ao próprio artigo/inciso/parágrafo/alínea podem passar se coincidirem com os metadados da fonte daquele item. Números divergentes continuam rejeitados. A verificação é textual e heurística.
- Preserva a rejeição de IDs inválidos, repetição, idioma não latino, conclusões categóricas de alguns tipos, baixa correspondência lexical, aspas não sustentadas e saída cortada. Uma nova tentativa é feita; se falhar, exibe somente as fontes.

## Teste no terminal

```
python -m py_compile app/service_v44.py app/validation_v44.py
python chat_v44.py
```

Na mesma sessão:

```
O que estabelece o artigo 5º da Constituição Federal?
E o inciso II?
Me dê um exemplo
```

O resultado desejado é uma explicação em português, citações válidas e um exemplo hipotético curto. Não garantimos que o modelo vai obedecer em todos os casos. Se houver rejeição, envie o aviso exibido. O nome e a versão de contrato retornados permanecem 4.4 para compatibilidade.

## Validação local

50 testes de regressão passaram, com SQLite temporário, cliente Ollama simulado e o PDF real enviado. O arquivo `resultado-testes-v44.txt` contém a saída. Não foi executado o modelo Qwen real neste ambiente. O filtro textual não é validação jurídica, nem substitui conferência humana.
