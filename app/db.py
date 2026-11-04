
import sqlite3

from flask import current_app, g


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (
        role IN ('administrador', 'operador', 'gerente')
    ),
    active INTEGER NOT NULL DEFAULT 1,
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
    active INTEGER NOT NULL DEFAULT 1,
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
    status TEXT NOT NULL DEFAULT 'rascunho',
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
    position INTEGER NOT NULL,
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
    version INTEGER NOT NULL DEFAULT 1,
    deleted_at TEXT,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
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

CREATE INDEX IF NOT EXISTS idx_items_update
    ON price_update_items(update_id, position);

CREATE INDEX IF NOT EXISTS idx_items_supplier
    ON price_update_items(supplier_id);

CREATE INDEX IF NOT EXISTS idx_audit_created
    ON audit_logs(created_at);

CREATE INDEX IF NOT EXISTS idx_updates_status
    ON price_updates(status);
"""


def migrate_database(db):
    """
    Migra bancos existentes sem apagar dados.
    A execução pode ser repetida com segurança.
    """

    columns = {
        row["name"]
        for row in db.execute(
            "PRAGMA table_info(price_update_items)"
        ).fetchall()
    }

    if "input_ipi" not in columns:
        db.execute(
            "ALTER TABLE price_update_items ADD COLUMN input_ipi TEXT"
        )

    update_columns = {
        row["name"]
        for row in db.execute(
            "PRAGMA table_info(price_updates)"
        ).fetchall()
    }

    if "deleted_at" not in update_columns:
        db.execute(
            "ALTER TABLE price_updates ADD COLUMN deleted_at TEXT"
        )

    # Normaliza o nome do status terminal adotado pelo fluxo de três etapas.
    db.execute(
        "UPDATE price_updates SET status='finalizado' WHERE status='finalizada'"
    )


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
            db.executescript(SCHEMA)

            # Atualiza bancos que já existiam antes da inclusão do IPI.
            migrate_database(db)

            db.commit()

        except Exception:
            db.rollback()
            raise
