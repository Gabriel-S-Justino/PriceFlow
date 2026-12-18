
import sqlite3

from flask import current_app, g


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    username TEXT COLLATE NOCASE UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (
        role IN ('administrador', 'operador', 'gerente')
    ),
    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
    failed_logins INTEGER NOT NULL DEFAULT 0,
    locked_until TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS suppliers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL COLLATE NOCASE UNIQUE,
    origin TEXT NOT NULL CHECK (origin IN ('N', 'I')),
    ipi TEXT NOT NULL,
    simples TEXT NOT NULL,
    freight TEXT NOT NULL,
    margin_old TEXT NOT NULL,
    margin_manual TEXT,
    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS global_settings (
    id INTEGER PRIMARY KEY,
    category TEXT,
    key TEXT UNIQUE NOT NULL,
    name TEXT,
    value TEXT NOT NULL,
    unit TEXT,
    description TEXT,
    updated_by INTEGER REFERENCES users(id),
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS price_updates (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    reference_date TEXT NOT NULL,
    reference_year INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'rascunho' CHECK(status IN ('rascunho','em_analise','finalizado')),
    revision_of INTEGER REFERENCES price_updates(id),
    created_by INTEGER REFERENCES users(id),
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    finalized_by INTEGER REFERENCES users(id),
    finalized_at TEXT,
    settings_snapshot TEXT NOT NULL DEFAULT '{}',
    engine_version TEXT DEFAULT '1.0',
    deleted_at TEXT
);

CREATE TABLE IF NOT EXISTS price_update_items (
    id INTEGER PRIMARY KEY,
    update_id INTEGER NOT NULL REFERENCES price_updates(id),
    position INTEGER NOT NULL CHECK(position > 0),
    supplier_id INTEGER REFERENCES suppliers(id),
    supplier_snapshot TEXT,
    reference TEXT,
    input_year INTEGER,
    input_obs TEXT,
    input_old_cost TEXT,
    input_h_manual TEXT,
    input_ipi TEXT,
    input_z TEXT,
    z_entered_by INTEGER REFERENCES users(id),
    z_entered_at TEXT,
    input_x TEXT DEFAULT '0',
    input_y TEXT DEFAULT '0',
    input_aa_manual TEXT,
    note_ab TEXT,
    version INTEGER NOT NULL DEFAULT 1 CHECK(version > 0),
    deleted_at TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(update_id, position)
);

CREATE TABLE IF NOT EXISTS price_update_item_values (
    item_id INTEGER NOT NULL REFERENCES price_update_items(id) ON DELETE CASCADE,
    column_code TEXT NOT NULL,
    calculated TEXT,
    effective TEXT,
    PRIMARY KEY (item_id, column_code)
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    action TEXT NOT NULL,
    entity TEXT,
    entity_id TEXT,
    old_values TEXT,
    new_values TEXT,
    ip TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS login_rate_limits (
    bucket_key TEXT PRIMARY KEY,
    window_started INTEGER NOT NULL,
    attempts INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS user_session_versions (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    version INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS supplier_history (
    id INTEGER PRIMARY KEY,
    supplier_id INTEGER REFERENCES suppliers(id),
    changed_by INTEGER REFERENCES users(id),
    changed_at TEXT DEFAULT CURRENT_TIMESTAMP,
    old_values TEXT,
    new_values TEXT
);

CREATE TABLE IF NOT EXISTS global_settings_history (
    id INTEGER PRIMARY KEY,
    setting_id INTEGER REFERENCES global_settings(id),
    old_value TEXT,
    new_value TEXT,
    changed_by INTEGER REFERENCES users(id),
    changed_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at INTEGER NOT NULL,
    last_seen INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_outbox (
    id INTEGER PRIMARY KEY REFERENCES audit_logs(id) ON DELETE CASCADE,
    event_time TEXT NOT NULL,
    content TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS item_overrides (
    id INTEGER PRIMARY KEY,
    item_id INTEGER NOT NULL REFERENCES price_update_items(id),
    column_code TEXT NOT NULL CHECK(column_code IN ('H','AA','AC','AD','AE','AF','AG')),
    old_value TEXT,
    new_value TEXT,
    changed_by INTEGER REFERENCES users(id),
    changed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_updates_owner_status ON price_updates(created_by,status,deleted_at);
CREATE INDEX IF NOT EXISTS idx_items_update_active ON price_update_items(update_id,deleted_at,position);
CREATE INDEX IF NOT EXISTS idx_items_overrides ON item_overrides(item_id,column_code,id);
CREATE INDEX IF NOT EXISTS idx_items_update
    ON price_update_items(update_id, position);

CREATE INDEX IF NOT EXISTS idx_items_supplier
    ON price_update_items(supplier_id);

CREATE INDEX IF NOT EXISTS idx_audit_created
    ON audit_logs(created_at);

CREATE INDEX IF NOT EXISTS idx_updates_status
    ON price_updates(status);
"""


SCHEMA_VERSION = 4
LEGACY_TABLES = (
    'users', 'suppliers', 'global_settings', 'price_updates',
    'price_update_items', 'price_update_item_values', 'audit_logs',
    'supplier_history', 'global_settings_history', 'login_rate_limits',
    'user_session_versions',
)


def _execute_schema(db):
    # These statements are static SQL controlled by the application, not user inputs.
    for statement in SCHEMA.split(';'):
        if statement.strip():
            db.execute(statement)


def migrate_database(db):
    """Upgrade existing SQLite installations atomically, preserving their rows.

    Rebuild legacy tables to enforce constraints that CREATE IF NOT EXISTS cannot add.
    Invalid historical references or duplicate positions abort and roll back the
    entire migration. Correct the data on a backup before retrying.
    """
    db.execute('PRAGMA foreign_keys=OFF')
    db.execute('PRAGMA legacy_alter_table=ON')
    try:
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT DEFAULT CURRENT_TIMESTAMP)')
        version = db.execute('SELECT COALESCE(MAX(version),0) FROM schema_migrations').fetchone()[0]
        if version > SCHEMA_VERSION:
            raise RuntimeError('Banco criado por uma versão mais recente do PriceFlow.')
        if version < SCHEMA_VERSION:
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            existing = [table for table in LEGACY_TABLES if table in tables]
            # Normalize terminal status before enforcing its CHECK.
            if 'price_updates' in existing:
                db.execute("UPDATE price_updates SET status='finalizado' WHERE status='finalizada'")
            for table in existing:
                db.execute(f'ALTER TABLE "{table}" RENAME TO "_legacy_{table}"')
            _execute_schema(db)
            for table in existing:
                old = {row[1] for row in db.execute(f'PRAGMA table_info("_legacy_{table}")')}
                cols = [row[1] for row in db.execute(f'PRAGMA table_info("{table}")') if row[1] in old]
                names = ','.join(f'"{name}"' for name in cols)
                db.execute(f'INSERT INTO "{table}" ({names}) SELECT {names} FROM "_legacy_{table}"')
            for table in reversed(existing):
                db.execute(f'DROP TABLE "_legacy_{table}"')
            _execute_schema(db)  # Recreate indexes formerly attached to legacy tables.
            for number in range(1, SCHEMA_VERSION + 1):
                db.execute('INSERT OR IGNORE INTO schema_migrations(version) VALUES(?)', (number,))
        else:
            _execute_schema(db)
        if db.execute('PRAGMA foreign_key_check').fetchone():
            raise RuntimeError('Migração abortada: referências inválidas no banco legado.')
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.execute('PRAGMA legacy_alter_table=OFF')
        db.execute('PRAGMA foreign_keys=ON')


def get_db():
    if "db" not in g:
        db = sqlite3.connect(
            current_app.config["DATABASE"],
            timeout=10,
            isolation_level="DEFERRED",
        )

        db.row_factory = sqlite3.Row

        # Integridade referencial e concorrência.
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA busy_timeout = 10000")
        db.execute("PRAGMA journal_mode = WAL")

        g.db = db

    return g.db


def close_db(error=None):
    db = g.pop("db", None)

    if db is not None:
        if db.in_transaction:
            db.rollback()

        db.close()


def init_app(app):
    app.teardown_appcontext(close_db)

    with app.app_context():
        db = get_db()

        try:
            migrate_database(db)

        except Exception:
            db.rollback()
            raise
