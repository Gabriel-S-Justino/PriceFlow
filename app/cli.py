
import click
import sqlite3
from getpass import getuser
from werkzeug.security import generate_password_hash
from app.db import get_db
from app.services.audit_service import record_audit, commit_with_audit, flush_pending_audit


def register(app):

    def create_account(role):
        name = click.prompt('Nome').strip()
        username = click.prompt('Usuário').strip()

        if not name or not username or len(name) > 120 or len(username) > 80:
            raise click.ClickException(
                'Nome e usuário são obrigatórios (máximo de 120 e 80 caracteres).'
            )

        password = click.prompt(
            'Senha',
            hide_input=True,
            confirmation_prompt=True
        )

        if not 10 <= len(password) <= 1024:
            raise click.ClickException(
                'Senha deve ter entre 10 e 1024 caracteres.'
            )

        db = get_db()

        existing = db.execute(
            'SELECT id FROM users WHERE username = ? COLLATE NOCASE',
            (username,)
        ).fetchone()

        if existing:
            raise click.ClickException(
                'Este nome de usuário já está cadastrado.'
            )

        try:
            cursor = db.execute(
                """
                INSERT INTO users
                    (name, username, password_hash, role, active)
                VALUES (?, ?, ?, ?, 1)
                """,
                (
                    name,
                    username,
                    generate_password_hash(password),
                    role
                )
            )
            record_audit(
                db, 'criar_usuario', 'users', cursor.lastrowid,
                new={'name': name, 'username': username, 'role': role, 'active': 1},
                actor_label=f'Cadastro via CLI ({getuser()})'
            )
            commit_with_audit(db)

        except sqlite3.IntegrityError as e:
            db.rollback()
            raise click.ClickException(
                f'Não foi possível cadastrar o usuário: {e}'
            )

        except Exception as e:
            db.rollback()
            raise click.ClickException(
                f'Erro ao cadastrar usuário: {e}'
            )

        click.echo(
            f'Usuário "{username}" criado com perfil "{role}".'
        )

    @app.cli.command('create-admin')
    def create_admin():
        """Cria um administrador."""
        create_account('administrador')

    @app.cli.command('create-user')
    @click.option(
        '--role',
        type=click.Choice(
            ['gerente', 'operador'],
            case_sensitive=False
        ),
        prompt='Perfil',
        help='Perfil do usuário: gerente ou operador.'
    )
    def create_user(role):
        """Cria um usuário gerente ou operador."""
        create_account(role.lower())

    @app.cli.command('backup')
    @click.argument('destination')
    def backup(destination):
        """Executa backup quente do banco SQLite."""
        src = get_db()
        dest = sqlite3.connect(destination)

        try:
            src.backup(dest)
        except Exception as e:
            raise click.ClickException(
                f'Erro ao executar backup: {e}'
            )
        finally:
            dest.close()

        record_audit(
            src, 'backup_banco', 'backup', destination,
            new={'destination': destination},
            actor_label=f'Backup via CLI ({getuser()})'
        )
        commit_with_audit(src)

        click.echo(
            f'Backup gravado com sucesso em: {destination}'
        )

    @app.cli.command('check-integrity')
    def check_integrity():
        """Verifica integridade das tabelas do sistema."""
        db = get_db()

        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok' or db.execute('PRAGMA foreign_key_check').fetchone():
            raise click.ClickException('Banco apresenta inconsistências de integridade.')
        tables = [
            row[0]
            for row in db.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                """
            ).fetchall()
        ]

        required = [
            'users',
            'suppliers',
            'global_settings',
            'price_updates',
            'price_update_items',
            'audit_logs',
            'login_rate_limits',
            'user_session_versions', 'sessions', 'audit_outbox', 'item_overrides',
            'price_update_item_values', 'schema_migrations', 'supplier_history', 'global_settings_history'
        ]

        missing = [
            table for table in required
            if table not in tables
        ]

        if missing:
            raise click.ClickException(
                f'Tabelas ausentes no banco: {", ".join(missing)}'
            )

        admin_count = db.execute(
            """
            SELECT COUNT(*)
            FROM users
            WHERE role = 'administrador' AND active = 1
            """
        ).fetchone()[0]

        manager_count = db.execute(
            """
            SELECT COUNT(*)
            FROM users
            WHERE role = 'gerente' AND active = 1
            """
        ).fetchone()[0]

        operator_count = db.execute(
            """
            SELECT COUNT(*)
            FROM users
            WHERE role = 'operador' AND active = 1
            """
        ).fetchone()[0]

        suppliers_count = db.execute(
            """
            SELECT COUNT(*)
            FROM suppliers
            WHERE active = 1
            """
        ).fetchone()[0]

        settings_count = db.execute(
            """
            SELECT COUNT(*)
            FROM global_settings
            """
        ).fetchone()[0]

        click.echo('[OK] Banco de dados e tabelas estruturados.')
        click.echo(f'[OK] Administradores ativos: {admin_count}')
        click.echo(f'[OK] Gerentes ativos: {manager_count}')
        click.echo(f'[OK] Operadores ativos: {operator_count}')
        click.echo(f'[OK] Fornecedores ativos: {suppliers_count}')
        click.echo(f'[OK] Parâmetros globais: {settings_count}')

        if admin_count == 0:
            click.echo(
                '[AVISO] Nenhum administrador ativo encontrado. '
                'Use: flask --app run.py create-admin'
            )

    @app.cli.command('flush-audit')
    def flush_audit():
        """Retry pending audit file deliveries."""
        flush_pending_audit(get_db(), limit=10000)
        pending = get_db().execute('SELECT count(*) FROM audit_outbox').fetchone()[0]
        click.echo(f'Eventos pendentes: {pending}')
