-- Cria buckets persistentes para limitar tentativas de autenticação.
CREATE TABLE IF NOT EXISTS login_rate_limits (
    bucket_key TEXT PRIMARY KEY,
    window_started INTEGER NOT NULL,
    attempts INTEGER NOT NULL
);

-- Versão persistente permite revogar cookies já emitidos após troca de credencial.
CREATE TABLE IF NOT EXISTS user_session_versions (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    version INTEGER NOT NULL DEFAULT 1
);
