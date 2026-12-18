"""Autenticação com respostas uniformes e limitação persistente de tentativas."""

import hashlib
import hmac
import time

from flask import current_app, session
from werkzeug.security import check_password_hash, generate_password_hash


LOGIN_WINDOW_SECONDS = 15 * 60
LOGIN_IP_LIMIT = 30
LOGIN_IDENTITY_LIMIT = 20
MAX_LOGIN_USERNAME = 80
MAX_LOGIN_PASSWORD = 1024
_DUMMY_PASSWORD_HASH = generate_password_hash('priceflow-invalid-login-placeholder')


def current_user(db):
    uid = session.get('uid')
    return db.execute(
        'SELECT * FROM users WHERE id=? AND active=1', (uid,)
    ).fetchone() if uid else None


def _bucket_key(value):
    secret = str(current_app.config['SECRET_KEY']).encode('utf-8')
    return hmac.new(secret, value.encode('utf-8'), hashlib.sha256).hexdigest()


def _consume_bucket(db, key, now, limit):
    window_started = now - now % LOGIN_WINDOW_SECONDS
    db.execute(
        '''INSERT INTO login_rate_limits(bucket_key, window_started, attempts)
           VALUES (?, ?, 1)
           ON CONFLICT(bucket_key) DO UPDATE SET
               attempts=CASE
                   WHEN login_rate_limits.window_started=excluded.window_started
                   THEN login_rate_limits.attempts+1
                   ELSE 1
               END,
               window_started=excluded.window_started''',
        (key, window_started)
    )
    attempts = db.execute(
        'SELECT attempts FROM login_rate_limits WHERE bucket_key=?', (key,)
    ).fetchone()['attempts']
    return attempts <= limit


def _current_bucket_attempts(db, key, now):
    window_started = now - now % LOGIN_WINDOW_SECONDS
    row = db.execute(
        'SELECT attempts FROM login_rate_limits WHERE bucket_key=? AND window_started=?',
        (key, window_started)
    ).fetchone()
    return row['attempts'] if row else 0


def login(db, username, password, remote_addr):
    """Valida credenciais após aplicar limites por origem e identificador."""
    if (
        not isinstance(username, str)
        or not isinstance(password, str)
        or len(username) > MAX_LOGIN_USERNAME
        or len(password) > MAX_LOGIN_PASSWORD
    ):
        return None, 'invalid'

    normalized_username = username.strip().casefold()
    if not normalized_username:
        return None, 'invalid'

    now = int(time.time())
    ip_key = _bucket_key(f'ip:{remote_addr or "unknown"}')
    identity_key = _bucket_key(f'identity:{normalized_username}')
    allowed_ip = _consume_bucket(db, ip_key, now, LOGIN_IP_LIMIT)
    allowed_identity = allowed_ip and _consume_bucket(db, identity_key, now, LOGIN_IDENTITY_LIMIT)
    db.execute(
        'DELETE FROM login_rate_limits WHERE window_started < ?',
        (now - 24 * 60 * 60,)
    )
    db.commit()

    if not allowed_ip or not allowed_identity:
        return None, 'limited'

    user = db.execute(
        '''SELECT u.*, COALESCE(v.version, 1) AS session_version
           FROM users u LEFT JOIN user_session_versions v ON v.user_id=u.id
           WHERE u.username=?''',
        (username.strip(),)
    ).fetchone()
    hash_to_check = user['password_hash'] if user else _DUMMY_PASSWORD_HASH
    password_matches = check_password_hash(hash_to_check, password)

    if not user or not user['active'] or not password_matches:
        return None, 'invalid'

    db.execute('UPDATE login_rate_limits SET attempts=MAX(attempts-1,0) WHERE bucket_key=? AND window_started=?',
               (identity_key, now - now % LOGIN_WINDOW_SECONDS))
    db.commit()
    return user, None
