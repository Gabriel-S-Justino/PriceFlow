# Segurança do PriceFlow

Este documento descreve os controles implementados e as medidas necessárias na operação. A aplicação é voltada a uma rede interna controlada; ela não configura TLS, proxy reverso, firewall ou gestão de segredos do servidor.

## Autenticação e sessões

- Senhas são armazenadas como hashes criados pelo Werkzeug; a aplicação não registra senhas ou hashes na auditoria.
- Falhas de autenticação retornam a mesma mensagem para usuário inexistente, senha incorreta e conta inativa. Para usuário inexistente, a aplicação também executa uma verificação de hash fictícia para reduzir diferenças de tempo.
- Login é limitado a **30 tentativas por endereço de origem** e **20 falhas por identificador de usuário**, cada limite em uma janela fixa de 15 minutos. Tentativas por usuário são agrupadas sem distinção entre maiúsculas e minúsculas; a autenticação em si continua usando o identificador armazenado.
- Os identificadores de origem e usuário são armazenados como HMAC-SHA256 com a `SECRET_KEY`, sem guardar IP ou nome de usuário no contador. Contadores com mais de 24 horas são removidos durante novas tentativas de login.
- Os cookies usam `HttpOnly` e `SameSite=Lax`. Em produção, `SESSION_COOKIE_SECURE` é verdadeiro por padrão e deve permanecer assim quando o navegador acessa o sistema por HTTPS. O token CSRF é necessário em operações que alteram dados.
- Alterações de senha, perfil ou ativação revogam sessões já emitidas para a conta. Mudanças de papel são verificadas novamente no banco em cada requisição autenticada.
- O login aceita nomes de usuário de até 80 caracteres e senhas de até 1024 caracteres; cadastros exigem senha com pelo menos 10 caracteres.

## Requisições, autorização e dados

- Corpos de requisição têm limite global de 2 MB e o endpoint de login limita o corpo a 8 KB.
- Rotas de escrita exigem sessão e token CSRF. Operações administrativas também verificam o perfil no servidor; acesso a lotes verifica proprietário e estado do lote.
- JSON de escrita precisa ser um objeto. Campos de texto e números têm validação de tipo e limites antes de persistir. Consultas usam parâmetros SQL.
- Respostas da API usam `Cache-Control: no-store`. Erros 400, 413 e 500 não retornam detalhes internos ao cliente.
- Exportações Excel tratam campos de texto como texto, evitando que conteúdo informado pelo usuário seja interpretado como fórmula.
- O health check público informa apenas `status` e código HTTP, sem revelar ambiente ou estado detalhado do banco.

## Transporte e execução

- O `SESSION_COOKIE_SECURE` do `.env.example` está habilitado. Para desenvolvimento por HTTP em `localhost`, configure `SESSION_COOKIE_SECURE=false` apenas no `.env` local. Não use essa exceção em produção.
- A aplicação não fornece HTTPS nem redirecionamento HTTP para HTTPS. Em rede, coloque-a atrás de proxy reverso com TLS e firewall restritivo, ou mantenha o acesso em uma rede privada confiável.
- O servidor de desenvolvimento força escuta em `127.0.0.1`; ele não deve ser usado para servir usuários. Para execução normal, use Waitress.
- O controle de tentativas usa `request.remote_addr`. O PriceFlow não confia automaticamente em `X-Forwarded-For`. Se todos os acessos vierem por um proxy, eles podem compartilhar o mesmo limite por origem; configure uma integração de proxy confiável antes de alterar esse comportamento.
- Use uma `SECRET_KEY` longa e aleatória, exclusiva por instalação, fora do controle de versão. Restringa permissões do `.env`, banco SQLite, backups e arquivos em `logs/`.

## Migração e verificação

A migração `database/migrations/003_login_rate_limits.sql` cria os contadores de tentativas e as versões de sessão; `003_login_rate_limits_down.sql` remove essas estruturas. O esquema idempotente e as atualizações compatíveis com bancos existentes são aplicados por `app/db.py` na inicialização. Faça backup antes de qualquer reversão manual.

Os testes de segurança estão em `tests/test_security.py` e cobrem resposta uniforme de login, limitação, anonimização dos contadores, revogação de sessão, health check, validação de entrada e atributos do cookie. Execute `pytest -q` na raiz.

## Limites operacionais

O limitador depende de um banco SQLite compartilhado entre os processos da aplicação. Reiniciar o processo não zera os contadores. A janela fixa pode permitir rajadas em sua borda; o uso de HTTPS, senha forte, firewall e monitoramento continuam necessários. O serviço não possui integração configurada com provedor de identidade, MFA ou proteção contra ataques distribuídos por múltiplas origens.
