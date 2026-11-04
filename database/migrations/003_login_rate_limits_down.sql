-- Reverte a migração 003 e remove somente os contadores do limitador.
DROP TABLE IF EXISTS login_rate_limits;
DROP TABLE IF EXISTS user_session_versions;
