from datetime import datetime
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app
from app.db import get_db
from app.services.audit_service import record_audit, commit_with_audit
from werkzeug.security import generate_password_hash


def test_audit_writes_readable_daily_file_and_redacts_credentials(tmp_path):
    logs_dir = tmp_path / 'logs'
    app = create_app({
        'TESTING': True,
        'DATABASE': str(tmp_path / 'audit.sqlite'),
        'AUDIT_LOG_DIR': str(logs_dir),
        'SECRET_KEY': 'audit-test-secret'
    })
    with app.app_context():
        db = get_db()
        user_id = db.execute(
            'INSERT INTO users(name,username,password_hash,role) VALUES(?,?,?,?)',
            ('Ana Silva', 'ana', generate_password_hash('not-a-log-value'), 'administrador')
        ).lastrowid
        record_audit(
            db,
            'alterar_usuario',
            'users',
            user_id,
            old={'role': 'operador'},
            new={'role': 'administrador', 'password': 'must-not-be-written'},
            user_id=user_id,
            ip='127.0.0.1',
            timestamp=datetime(2026, 11, 3, 9, 7, 5, tzinfo=ZoneInfo('America/Fortaleza'))
        )
        commit_with_audit(db)

        log_file = logs_dir / '2026' / 'Novembro' / '03.log'
        content = log_file.read_text(encoding='utf-8')
        assert '[03/11/2026 09:07:05 -0300]' in content
        assert 'Ana Silva (@ana, perfil: administrador' in content
        assert 'Alterou um usuário' in content
        assert 'operador' in content and 'administrador' in content
        assert '127.0.0.1' in content
        assert 'must-not-be-written' not in content

        audit_row = db.execute(
            'SELECT action, user_id FROM audit_logs ORDER BY id DESC LIMIT 1'
        ).fetchone()
        assert audit_row['action'] == 'alterar_usuario'
        assert audit_row['user_id'] == user_id
