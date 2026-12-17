# Logs de auditoria

Os eventos ficam separados por data em `AAAA/Mês/DD.log`, por exemplo `2026/Novembro/03.log`. Cada bloco informa data e hora local de Fortaleza, usuário ou processo responsável, ação, registro, diferenças entre valores anteriores e novos e endereço de origem.

Os arquivos são gerados em UTF-8. Senhas, hashes de senha, tokens CSRF e segredos são removidos dos detalhes. Os eventos também são mantidos na tabela `audit_logs` do SQLite.

A tabela `audit_outbox` registra entregas pendentes na mesma transação da alteração.
Após confirmar, o serviço tenta gravar os arquivos. Em caso de falha de I/O, o
evento permanece no banco. Para reprocessar: `flask --app run.py flush-audit`.
A entrega é de pelo menos uma vez: uma interrupção entre a escrita e a confirmação
pode gerar duplicata, identificável pelo ID do evento. O banco é a fonte de verdade.
