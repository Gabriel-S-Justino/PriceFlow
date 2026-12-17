import hmac
import hashlib
import time
import secrets
from functools import wraps

from flask import Blueprint, current_app, jsonify, request, session

from app.db import get_db
from app.services.audit_service import record_audit, commit_with_audit
from app.services.auth_service import login


auth = Blueprint('auth', __name__, url_prefix='/api')


def require_user(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        uid = session.get('uid')
        if not uid:
            return jsonify(error='Autenticação necessária'), 401
        db = get_db()
        token = session.get('sid')
        if not token:
            session.clear()
            return jsonify(error='Sessão inválida'), 401
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        now = int(time.time())
        valid = db.execute(
            'SELECT last_seen FROM sessions WHERE token_hash=? AND user_id=? AND last_seen>=? AND created_at>=?',
            (token_hash, uid, now - current_app.config['SESSION_MINUTES'] * 60, now - 86400)
        ).fetchone()
        if not valid:
            session.clear()
            return jsonify(error='Sessão inválida ou expirada'), 401
        user = db.execute(
            '''SELECT u.role,u.active,COALESCE(v.version, 1) AS session_version
               FROM users u LEFT JOIN user_session_versions v ON v.user_id=u.id
               WHERE u.id=?''',
            (uid,)
        ).fetchone()
        if (
            not user or not user['active']
            or session.get('session_version') != user['session_version']
        ):
            session.clear()
            return jsonify(error='Sessão inválida ou usuário inativo'), 401
        session['role'] = user['role']
        if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
            csrf_token = session.get('csrf_token', '')
            request_token = request.headers.get('X-CSRFToken', '')
            if not csrf_token or not hmac.compare_digest(
                request_token.encode('utf-8'), csrf_token.encode('utf-8')
            ):
                return jsonify(error='CSRF inválido'), 400
        if valid['last_seen'] < now - 60:
            db.execute('UPDATE sessions SET last_seen=? WHERE token_hash=? AND last_seen<?',
                       (now, token_hash, now - 60))
            db.commit()
        return fn(*args, **kwargs)
    return wrapped


@auth.post('/login')
def do_login():
    if request.content_length is not None and request.content_length > 8192:
        return jsonify(error='Requisição de login excede o limite permitido.'), 413
    if len(request.get_data(cache=True)) > 8192:
        return jsonify(error='Requisição de login excede o limite permitido.'), 413
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error='Corpo JSON inválido.'), 400

    username = data.get('username')
    password = data.get('password')
    if not isinstance(username, str) or not isinstance(password, str):
        return jsonify(error='Usuário ou senha inválidos.'), 400

    db = get_db()
    user, error = login(db, username, password, request.remote_addr)
    if error == 'limited':
        return jsonify(error='Muitas tentativas. Aguarde antes de tentar novamente.'), 429
    if error:
        return jsonify(error='Usuário ou senha inválidos.'), 401

    session.clear()
    session.permanent = True
    session['uid'] = user['id']
    session['role'] = user['role']
    session['session_version'] = user['session_version']
    session['csrf_token'] = secrets.token_urlsafe(32)
    session['sid'] = secrets.token_urlsafe(32)
    now = int(time.time())
    db.execute('DELETE FROM sessions WHERE last_seen<? OR created_at<?',
               (now - current_app.config['SESSION_MINUTES'] * 60, now - 86400))
    db.execute('INSERT INTO sessions(token_hash,user_id,created_at,last_seen) VALUES(?,?,?,?)',
               (hashlib.sha256(session['sid'].encode()).hexdigest(), user['id'], now, now))
    record_audit(db, 'login', 'users', user['id'])
    commit_with_audit(db)
    return jsonify(
        id=user['id'], name=user['name'], username=user['username'],
        role=user['role'], csrf_token=session['csrf_token']
    )


@auth.post('/logout')
@require_user
def logout():
    db = get_db()
    uid = session['uid']
    db.execute('DELETE FROM sessions WHERE token_hash=?', (hashlib.sha256(session['sid'].encode()).hexdigest(),))
    record_audit(db, 'logout', 'users', uid)
    commit_with_audit(db)
    session.clear()
    return jsonify(ok=True)


@auth.get('/me')
@require_user
def me():
    user = get_db().execute(
        'SELECT id,name,username,role,created_at FROM users WHERE id=? AND active=1',
        (session['uid'],)
    ).fetchone()
    if not user:
        session.clear()
        return jsonify(error='Usuário não encontrado ou inativo'), 401
    result = dict(user)
    result['csrf_token'] = session.get('csrf_token')
    return jsonify(result)
