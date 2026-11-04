from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app
from app.db import get_db
from app.services import auth_service
from werkzeug.security import generate_password_hash


def make_app(tmp_path):
    app = create_app({
        'TESTING': True,
        'DATABASE': str(tmp_path / 'security.sqlite'),
        'SECRET_KEY': 'security-test-secret',
        'AUDIT_LOG_DIR': str(tmp_path / 'logs'),
        'SESSION_COOKIE_SECURE': True,
    })
    with app.app_context():
        db = get_db()
        db.execute(
            'INSERT INTO users(name,username,password_hash,role) VALUES(?,?,?,?)',
            ('Admin', 'admin', generate_password_hash('long-test-password'), 'administrador')
        )
        db.commit()
    return app


def test_login_errors_are_uniform_limited_and_not_cached(tmp_path, monkeypatch):
    monkeypatch.setattr(auth_service, 'LOGIN_IP_LIMIT', 10)
    monkeypatch.setattr(auth_service, 'LOGIN_IDENTITY_LIMIT', 2)
    app = make_app(tmp_path)
    client = app.test_client()

    malformed = client.post('/api/login', data='[]', content_type='application/json')
    assert malformed.status_code == 400
    oversized = client.post(
        '/api/login', data='x' * 8193, content_type='application/json'
    )
    assert oversized.status_code == 413
    wrong_password = client.post('/api/login', json={
        'username': 'admin', 'password': 'wrong-password'
    })
    missing_user = client.post('/api/login', json={
        'username': 'missing', 'password': 'wrong-password'
    })
    assert wrong_password.status_code == missing_user.status_code == 401
    assert wrong_password.get_json() == missing_user.get_json()
    assert wrong_password.headers['Cache-Control'] == 'no-store'

    client.environ_base['REMOTE_ADDR'] = '192.0.2.10'
    assert client.post('/api/login', json={
        'username': 'target', 'password': 'wrong-password'
    }).status_code == 401
    client.environ_base['REMOTE_ADDR'] = '192.0.2.11'
    assert client.post('/api/login', json={
        'username': 'target', 'password': 'wrong-password'
    }).status_code == 401
    client.environ_base['REMOTE_ADDR'] = '192.0.2.12'
    limited = client.post('/api/login', json={
        'username': 'target', 'password': 'wrong-password'
    })
    assert limited.status_code == 429

    with app.app_context():
        rows = get_db().execute('SELECT bucket_key FROM login_rate_limits').fetchall()
        keys = [row['bucket_key'] for row in rows]
        assert keys
        assert all('target' not in key and '192.0.2.' not in key for key in keys)


def test_user_password_change_revokes_existing_session(tmp_path):
    app = make_app(tmp_path)
    user_client = app.test_client()
    user_client.post('/api/login', json={
        'username': 'admin', 'password': 'long-test-password'
    })
    admin_client = app.test_client()
    login = admin_client.post('/api/login', json={
        'username': 'admin', 'password': 'long-test-password'
    })
    csrf = {'X-CSRFToken': login.get_json()['csrf_token']}

    changed = admin_client.put('/api/admin/users/1', headers=csrf, json={
        'password': 'a-different-long-password'
    })
    assert changed.status_code == 200
    assert user_client.get('/api/me').status_code == 401


def test_healthcheck_hides_database_and_environment_details(tmp_path):
    app = make_app(tmp_path)
    response = app.test_client().get('/api/health')
    assert response.status_code == 200
    assert response.get_json() == {'status': 'ok'}


def test_api_rejects_non_object_and_oversized_text_input(tmp_path):
    app = make_app(tmp_path)
    client = app.test_client()
    login = client.post('/api/login', json={
        'username': 'admin', 'password': 'long-test-password'
    })
    csrf = {'X-CSRFToken': login.get_json()['csrf_token']}

    non_object = client.post('/api/updates', headers=csrf, json=[])
    oversized_title = client.post('/api/updates', headers=csrf, json={
        'title': 'x' * 201, 'reference_date': '2026-11-04'
    })
    assert non_object.status_code == 400
    assert oversized_title.status_code == 400


def test_secure_session_cookie_is_enabled_when_configured(tmp_path):
    app = make_app(tmp_path)
    response = app.test_client().post('/api/login', json={
        'username': 'admin', 'password': 'long-test-password'
    })
    assert 'Secure' in response.headers['Set-Cookie']
    assert 'HttpOnly' in response.headers['Set-Cookie']
    assert 'SameSite=Lax' in response.headers['Set-Cookie']


def test_login_security_migration_down_is_reversible(tmp_path):
    app = make_app(tmp_path)
    with app.app_context():
        db = get_db()
        up_sql = Path('database/migrations/003_login_rate_limits.sql')
        db.executescript(up_sql.read_text(encoding='utf-8'))
        down_sql = Path('database/migrations/003_login_rate_limits_down.sql')
        db.executescript(down_sql.read_text(encoding='utf-8'))
        tables = {
            row['name'] for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        assert 'login_rate_limits' not in tables
        assert 'user_session_versions' not in tables

    restarted = create_app({
        'TESTING': True,
        'DATABASE': str(tmp_path / 'security.sqlite'),
        'SECRET_KEY': 'security-test-secret',
        'AUDIT_LOG_DIR': str(tmp_path / 'logs'),
    })
    with restarted.app_context():
        tables = {
            row['name'] for row in get_db().execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        assert 'login_rate_limits' in tables
        assert 'user_session_versions' in tables


def test_production_cookie_is_secure_by_default(tmp_path, monkeypatch):
    import app as app_module

    monkeypatch.setattr(app_module, 'load_dotenv', lambda: None)
    monkeypatch.setenv('FLASK_ENV', 'production')
    monkeypatch.delenv('SESSION_COOKIE_SECURE', raising=False)
    monkeypatch.delenv('FORCE_HTTPS', raising=False)
    app = create_app({
        'TESTING': True,
        'DATABASE': str(tmp_path / 'secure-default.sqlite'),
        'SECRET_KEY': 'secure-default-secret',
        'AUDIT_LOG_DIR': str(tmp_path / 'logs'),
    })
    assert app.config['SESSION_COOKIE_SECURE'] is True
