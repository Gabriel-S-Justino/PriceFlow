# Logs de auditoria

Os eventos ficam separados por data em `AAAA/Mês/DD.log`, por exemplo `2026/Novembro/03.log`. Cada bloco informa data e hora local de Fortaleza, usuário ou processo responsável, ação, registro, diferenças entre valores anteriores e novos e endereço de origem.

Os arquivos são gerados em UTF-8. Senhas, hashes de senha, tokens CSRF e segredos são removidos dos detalhes. Os eventos também são mantidos na tabela `audit_logs` do SQLite.
