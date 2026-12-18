# Banco de dados

O banco padrão `instance/priceflow.sqlite` é criado localmente e não é versionado.
A planilha em `tests/fixtures/demo.xlsx` contém somente dados fictícios de demonstração.
Não a importe por engano em um banco operacional.

## Migração para a versão 4

`app/db.py` é a fonte executável do esquema e das migrações. Os SQLs 001–003 em
`migrations/` são referências históricas; não devem ser aplicados manualmente
sobre a versão atual. A tabela `schema_migrations` registra as versões.

1. Pare a aplicação e faça backup consistente do SQLite e dos logs.
2. Teste a atualização em uma cópia isolada.
3. Inicie a nova versão apontando DATABASE à cópia.
4. Execute `flask --app run.py check-integrity` e homologue o fluxo de preços.

A migração normaliza status, reconstrói tabelas legadas conforme necessário,
adiciona sessões revogáveis, fila de auditoria, histórico de overrides e
restrições de integridade. A reconstrução é atômica e falha se houver violação
referencial. Não são inventadas informações ausentes no histórico legado.
Para voltar à versão anterior, restaure o backup anterior à migração, junto
com o código anterior; não execute os scripts down legados sobre a v4.

SQLite é adequado ao uso interno em uma única instalação com volume moderado.
O escritor único permanece uma limitação para concorrência de grande escala.
