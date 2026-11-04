# Banco de dados

O esquema inicial versionado está em `migrations/001_initial.sql`. A inicialização automática do Flask aplica o esquema idempotente de `app/db.py`. O arquivo `instance/priceflow.sqlite` distribuído neste pacote contém o cadastro inicial importado (134 fornecedores e 14 parâmetros); em uma instalação nova, use o script `scripts/import_excel.py` para reimportar/atualizar os cadastros sem duplicidade.

A migração `migrations/002_update_statuses.sql` normaliza lotes legados de `finalizada` para `finalizado`, preservando os dados. A inicialização do Flask aplica essa normalização automaticamente; para reversão manual, execute `migrations/002_update_statuses_down.sql` antes de voltar à versão anterior.

A migração `migrations/003_login_rate_limits.sql` adiciona as tabelas `login_rate_limits` e `user_session_versions`, usadas para limitar tentativas de login e revogar sessões após alterações críticas de conta. `app/db.py` cria essas tabelas idempotentemente na inicialização, inclusive em bancos existentes. Para reversão manual, faça backup e execute `migrations/003_login_rate_limits_down.sql` antes de voltar à versão anterior. Ao reiniciar esta versão da aplicação, o esquema cria as tabelas novamente.
