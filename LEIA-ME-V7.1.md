# VixLegen — V7.1: histórico permanente

Este pacote é uma atualização incremental da V5/V6/V7 já funcionando. Não reindexa o SQLite e não modifica o Qwen, embeddings ou o motor V4.4. Os arquivos da V7.1 são separados por projeto. Não copie as quatro pastas sobre um único repositório. Faça backup do MySQL e preserve os commits atuais.

## 1. Banco MySQL

Com o Java parado, no MySQL Workbench selecione o schema que seu backend realmente usa (`VixLegenDB` por padrão, ou `DB_NAME` se configurado). Execute todo `SQL/01_chat_historico.sql`. Cria somente `chat_ia_conversa` e `chat_ia_turno` (InnoDB, utf8mb4). Não altera tabelas existentes. A aplicação usa `ddl-auto=none`, por isso a migração é necessária. Verifique `SHOW TABLES LIKE 'chat_ia_%';`. Se já existirem tabelas com esses nomes de outro projeto, confira o schema antes de prosseguir.

## 2. Copiar arquivos (serviços parados)

- **Python:** mescle o conteúdo de `IA/` na raiz de `rag-juridico-ollama` (onde está `app/`); substitua `app/api_v5.py`. Preserve os demais arquivos.
- **Java:** mescle o conteúdo de `Java/` na pasta que contém o **pom.xml** do VixLegen em uso. Substitua os três arquivos Java existentes (`ChatIAController`, `ChatIAService`, `RagHttpClient`) e adicione `ChatHistoricoStore` e o teste. O HTTP/1.1 continua configurado. Não há mudanças em `pom.xml`, SecurityConfig ou nas outras classes.
- **Frontend:** copie o conteúdo de `Frontend/` para a pasta com `index.html`, substituindo `chat-v7.js` (a V7 anterior deve estar instalada). Não execute novamente `instalar-v7.py`. Se futuramente reinstalar V7 por cima, reaplique este arquivo.

## 3. Configurar chave interna

A rota `/chat/historico` exige a chave interna `RAG_API_KEY`. Execute uma vez, a partir da pasta deste pacote, no PowerShell:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\configurar-chave-local.ps1
```

O script reaproveita a chave de ambiente existente ou cria uma chave aleatória e a salva no ambiente do usuário Windows, fora dos repositórios. Não imprime a chave. Feche completamente a IDE e os terminais e reabra para que ambos os servidores recebam a mesma variável. O Java usa o valor padrão `${RAG_API_KEY:}`; se você sobrescreveu `rag.api-key` nas configurações, ajuste-o para usar a variável de ambiente. Não confunda essa chave com JWT_SECRET, nem coloque valores em arquivos versionados. Depois dessa configuração, chamadas diretas ao FastAPI requerem o cabeçalho `X-API-Key`; o navegador continua usando JWT somente com Java.

## 4. Iniciar

- Inicie o MySQL e Ollama como antes.
- Na raiz do RAG, com venv ativo: `python -m uvicorn app.api_v5:app --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers`.
- Compile e inicie o Java na IDE. Opcional: `mvn clean compile` e `mvn -Dtest=ChatIAHistoricoServiceTest test` (se Maven instalado, Java 26).
- Abra o Live Server, Ctrl+F5, faça login novamente, entre na IA. Clique em “Recarregar histórico” se necessário.

## 5. Teste funcional

1. Crie uma conversa e pergunte “O que estabelece o artigo 5º da Constituição Federal?”
2. Feche/abra a página ou recarregue; a conversa e as fontes devem reaparecer.
3. Reinicie Java e Python, faça login, reabra a conversa e pergunte “E o inciso II?”. O histórico do MySQL deve ser usado.
4. Crie outra conversa, pergunte sobre Java, volte para a primeira, renomeie-a e verifique a persistência. Exclua uma conversa de teste e recarregue; ela deve sumir do histórico.
5. Em outro usuário autorizado, confirme que não vê as conversas da primeira conta. Faça também o teste de UUID alheio via GET/POST autenticado (esperado 404). Não cole tokens aqui.

## 6. Contrato e decisões

Mantém `/chat/ia/health`, `POST /chat/ia/sessoes`, `POST /chat/ia/sessoes/{id}/mensagens`, `/reset` e `/encerrar`. Acrescenta `GET /chat/ia/sessoes`, `GET /chat/ia/sessoes/{id}`, `POST /chat/ia/sessoes/{id}/titulo`. `encerrar` passa a excluir permanentemente; o frontend pede confirmação. Usuário e empresa vêm do TenantAccessService; não aceitamos IDs de titulares ou histórico do navegador. GET mantém SCOPE_visualizar, POST mantém SCOPE_editar. Cada conversa tem UUID persistente. Java envia os últimos seis turnos válidos ao Python na rota interna autenticada; não depende de sessões em RAM. A resposta completa e fontes são salvas em JSON. Resposta truncada geral é exibida e salva, mas não entra na memória. Falha sem resposta válida não grava turno. Não há reenvio automático. Limites iniciais: 100 conversas por usuário/empresa, 200 turnos por conversa, pergunta até 4.000 caracteres. Não há migração do histórico temporário anterior à V7.1.

O SQL não cria FKs nas tabelas legadas de usuário/empresa, porque os tipos físicos do banco existente não foram inspecionados. O filtro por titular é obrigatório em todas as consultas; a exclusão de conversa remove seus turnos em cascata. A remoção definitiva de contas/empresas ainda deve incluir política de retenção e limpeza das conversas. Não use dados confidenciais até validar autorização, retenção, backups e ambiente real. O mecanismo de concorrência pressupõe apenas uma instância de Spring Boot; o RAG usa uma GPU por vez. O histórico permanente não é criptografado individualmente no MySQL; proteja banco e backups. Anexos, integração com processos, streaming persistente e refinamento jurídico ainda não fazem parte deste pacote.

## 7. Verificações

- `tests/resultado-api.txt`: 20 testes HTTP executados, com motor real, SQLite temporário e Ollama simulado; 5 testes novos de histórico. Não são testes do MySQL real.
- `tests/resultado-front.txt`: 5 testes de interface no Chromium com servidor simulado.
- `Java/src/test/.../ChatIAHistoricoServiceTest.java`: 5 testes JUnit/Mockito incluídos para execução na sua IDE; não executados aqui (Java 26/Maven não disponíveis).
- `node --check` e `py_compile` passaram. A compilação Spring Boot e a migração MySQL precisam ser executadas localmente. Nenhum commit foi feito pelo assistente.

## 8. Se precisar voltar à V7 anterior

Pare os serviços e restaure os arquivos Python/Java/frontend dos backups/commits anteriores. As tabelas novas podem permanecer no banco; não as apague se quiser preservar as conversas. O Java antigo não as consulta. A chave configurada ainda protege a API Python: mantenha ambos os serviços com a mesma chave ou remova a variável de ambiente de usuário somente se desejar restaurar o modo antigo sem chave. Não use `git reset --hard` sobre alterações não salvas.
