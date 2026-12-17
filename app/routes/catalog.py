"""PriceFlow — módulo catalog."""
from app.db import get_db
from app.routes.api_common import audit
from app.routes.api_common import bp
from app.routes.api_common import json_object
from app.routes.api_common import require_admin
from app.routes.auth import require_user
from app.services.audit_service import commit_with_audit
from app.services.transaction_service import transactional_write
from app.services.validation_service import integer
from app.services.validation_service import normalized_name
from app.services.validation_service import setting_amount
from app.services.validation_service import supplier_amounts
from flask import current_app
from flask import jsonify
from flask import request
from flask import session
from werkzeug.security import generate_password_hash
import json

@bp.get('/suppliers')
@require_user
def suppliers():
    db = get_db()
    q = request.args.get('q', '')

    rows = db.execute(
        '''
        SELECT * FROM suppliers
        WHERE name LIKE ? AND active=1
        ORDER BY name
        ''',
        (f'%{q}%',)
    ).fetchall()

    return jsonify([dict(row) for row in rows])


@bp.get('/settings')
@require_user
def get_settings():
    return jsonify([
        dict(row) for row in get_db().execute(
            'SELECT * FROM global_settings ORDER BY category, name'
        )
    ])


@bp.post('/settings/<key>')
@require_user
@transactional_write
def set_setting(key):
    if session.get('role') != 'administrador':
        return jsonify(error='Sem permissão'), 403

    db = get_db()
    data = json_object()
    if data is None:
        return jsonify(error='Corpo JSON inválido.'), 400

    old = db.execute(
        'SELECT * FROM global_settings WHERE key=?',
        (key,)
    ).fetchone()

    if not old:
        return jsonify(error='Parâmetro inexistente'), 404

    try:
        value = setting_amount(key, data['value'])
    except (KeyError, ValueError) as exc:
        return jsonify(error=str(exc)), 400

    try:
        db.execute(
            '''
            INSERT INTO global_settings_history(
                setting_id, old_value, new_value, changed_by
            )
            VALUES (?, ?, ?, ?)
            ''',
            (old['id'], old['value'], str(value), session['uid'])
        )

        db.execute(
            '''
            UPDATE global_settings
            SET value=?, updated_by=?, updated_at=CURRENT_TIMESTAMP
            WHERE key=?
            ''',
            (str(value), session['uid'], key)
        )

        audit(
            db,
            'alterar_parametro',
            'global_settings',
            key,
            {'value': old['value']},
            {'value': str(value)}
        )

        commit_with_audit(db)
        return jsonify(ok=True)

    except Exception:
        db.rollback()
        current_app.logger.exception(
            'Erro ao alterar parâmetro'
        )
        return jsonify(
            error='Erro interno ao alterar parâmetro.'
        ), 500


@bp.get('/admin/users')
@require_user
def admin_users():
    if not require_admin():
        return jsonify(error='Sem permissão'), 403
    rows = get_db().execute(
        'SELECT id,name,username,role,active,created_at FROM users ORDER BY name'
    )
    return jsonify([dict(row) for row in rows])


@bp.post('/admin/users')
@require_user
@transactional_write
def create_admin_user():
    if not require_admin():
        return jsonify(error='Sem permissão'), 403
    data = json_object()
    if data is None:
        return jsonify(error='Corpo JSON inválido.'), 400
    name = data.get('name', '')
    username = data.get('username', '')
    password = data.get('password', '')
    role = data.get('role')
    if not all(isinstance(value, str) for value in (name, username, password)):
        return jsonify(error='Nome, usuário e senha devem ser textos.'), 400
    name, username = name.strip(), username.strip()
    if not name or len(name) > 120 or not username or len(username) > 80 or not 10 <= len(password) <= 1024:
        return jsonify(error='Informe nome (até 120 caracteres), usuário (até 80) e senha (10 a 1024 caracteres).'), 400
    if role not in ('administrador', 'operador', 'gerente'):
        return jsonify(error='Perfil inválido.'), 400
    db = get_db()
    if any(row['username'].casefold() == username.casefold() for row in db.execute('SELECT username FROM users')):
        return jsonify(error='Esse nome de usuário já está em uso.'), 409
    try:
        cur = db.execute(
            'INSERT INTO users(name,username,password_hash,role) VALUES(?,?,?,?)',
            (name, username, generate_password_hash(password), role)
        )
        audit(db, 'criar_usuario', 'users', cur.lastrowid, new={'name': name, 'username': username, 'role': role})
        commit_with_audit(db)
        return jsonify(id=cur.lastrowid), 201
    except Exception as exc:
        db.rollback()
        if 'UNIQUE' in str(exc):
            return jsonify(error='Esse nome de usuário já está em uso.'), 409
        current_app.logger.exception('Erro ao criar usuário')
        return jsonify(error='Erro interno ao criar usuário.'), 500


@bp.put('/admin/users/<int:user_id>')
@require_user
@transactional_write
def update_admin_user(user_id):
    if not require_admin():
        return jsonify(error='Sem permissão'), 403
    data = json_object()
    if data is None:
        return jsonify(error='Corpo JSON inválido.'), 400
    db = get_db()
    user = db.execute('SELECT * FROM users WHERE id=?', (user_id,)).fetchone()
    if not user:
        return jsonify(error='Usuário não encontrado.'), 404
    name = data.get('name', user['name'])
    role = data.get('role', user['role'])
    active = data.get('active', user['active'])
    password = data.get('password', '')
    if not isinstance(name, str) or not isinstance(password, str) or not name.strip() or len(name) > 120 or len(password) > 1024 or role not in ('administrador', 'operador', 'gerente') or active not in (0, 1, True, False):
        return jsonify(error='Dados de usuário inválidos.'), 400
    name = name.strip()
    if user_id == session.get('uid') and (not active or role != 'administrador'):
        return jsonify(error='Não é permitido remover seu próprio acesso de administrador.'), 400
    revoke_sessions = int(
        bool(password)
        or role != user['role']
        or int(active) != user['active']
    )
    query = '''UPDATE users SET name=?,role=?,active=?,
               updated_at=CURRENT_TIMESTAMP'''
    fields = [name, role, int(active)]
    if password:
        if len(password) < 10:
            return jsonify(error='A senha deve ter pelo menos 10 caracteres.'), 400
        query += ',password_hash=?'
        fields.append(generate_password_hash(password))
    query += ' WHERE id=?'
    fields.append(user_id)
    db.execute(query, fields)
    if revoke_sessions:
        db.execute('DELETE FROM sessions WHERE user_id=?', (user_id,))
        db.execute(
            '''INSERT INTO user_session_versions(user_id,version) VALUES(?,2)
               ON CONFLICT(user_id) DO UPDATE SET version=version+1''',
            (user_id,)
        )
    audit(
        db, 'alterar_usuario', 'users', user_id,
        {'name': user['name'], 'role': user['role'], 'active': user['active']},
        {'name': name, 'role': role, 'active': int(active), 'password_changed': bool(password)}
    )
    commit_with_audit(db)
    return jsonify(ok=True)


@bp.post('/admin/suppliers')
@require_user
@transactional_write
def create_admin_supplier():
    if not require_admin():
        return jsonify(error='Sem permissão'), 403
    data = json_object()
    if data is None:
        return jsonify(error='Corpo JSON inválido.'), 400
    return save_admin_supplier(None, data)


@bp.get('/admin/suppliers')
@require_user
def admin_supplier_list():
    if not require_admin():
        return jsonify(error='Sem permissão'), 403
    rows = get_db().execute('SELECT * FROM suppliers ORDER BY name')
    return jsonify([dict(row) for row in rows])


@bp.put('/admin/suppliers/<int:supplier_id>')
@require_user
@transactional_write
def update_admin_supplier(supplier_id):
    if not require_admin():
        return jsonify(error='Sem permissão'), 403
    data = json_object()
    if data is None:
        return jsonify(error='Corpo JSON inválido.'), 400
    return save_admin_supplier(supplier_id, data)


def save_admin_supplier(supplier_id, data):
    if not isinstance(data, dict):
        return jsonify(error='Corpo JSON inválido.'), 400
    name = data.get('name', '')
    origin = data.get('origin')
    if not isinstance(name, str) or not name.strip() or len(name) > 200 or origin not in ('N', 'I'):
        return jsonify(error='Nome e origem válida (N ou I) são obrigatórios.'), 400
    name = name.strip()
    try:
        numbers, margin_manual = supplier_amounts(data)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    db = get_db()
    if any(
        normalized_name(row['name']) == normalized_name(name)
        and row['id'] != supplier_id
        for row in db.execute('SELECT id,name FROM suppliers')
    ):
        return jsonify(error='Já existe um fornecedor com esse nome.'), 409
    try:
        if supplier_id is None:
            cur = db.execute(
                'INSERT INTO suppliers(name,origin,ipi,simples,freight,margin_old,margin_manual) VALUES(?,?,?,?,?,?,?)',
                (name, origin, *numbers, margin_manual)
            )
            supplier_id = cur.lastrowid
            action = 'criar_fornecedor'
        else:
            old = db.execute('SELECT * FROM suppliers WHERE id=?', (supplier_id,)).fetchone()
            if not old:
                return jsonify(error='Fornecedor não encontrado.'), 404
            old_values = {
                key: old[key]
                for key in ('name', 'origin', 'ipi', 'simples', 'freight', 'margin_old', 'margin_manual', 'active')
            }
            raw_active = data.get('active', old['active'])
            if raw_active not in (0, 1, True, False):
                return jsonify(error='Status do fornecedor inválido.'), 400
            active = int(raw_active)
            db.execute(
                '''UPDATE suppliers SET name=?,origin=?,ipi=?,simples=?,freight=?,margin_old=?,margin_manual=?,active=?,
                   updated_at=CURRENT_TIMESTAMP WHERE id=?''',
                (name, origin, *numbers, margin_manual, active, supplier_id)
            )
            action = 'alterar_fornecedor'
        if action == 'criar_fornecedor':
            old_values = None
        new_values = {
            'name': name, 'origin': origin, 'ipi': numbers[0],
            'simples': numbers[1], 'freight': numbers[2],
            'margin_old': numbers[3], 'margin_manual': margin_manual,
            'active': 1 if action == 'criar_fornecedor' else active
        }
        db.execute('INSERT INTO supplier_history(supplier_id,changed_by,old_values,new_values) VALUES(?,?,?,?)',
                   (supplier_id, session['uid'], json.dumps(old_values), json.dumps(new_values)))
        audit(db, action, 'suppliers', supplier_id, old=old_values, new=new_values)
        commit_with_audit(db)
        return jsonify(id=supplier_id), 201 if action == 'criar_fornecedor' else 200
    except Exception as exc:
        db.rollback()
        if 'UNIQUE' in str(exc):
            return jsonify(error='Já existe um fornecedor com esse nome.'), 409
        current_app.logger.exception('Erro ao salvar fornecedor')
        return jsonify(error='Erro interno ao salvar fornecedor.'), 500


@bp.delete('/admin/suppliers/<int:supplier_id>')
@require_user
@transactional_write
def deactivate_admin_supplier(supplier_id):
    if not require_admin():
        return jsonify(error='Sem permissão'), 403
    db = get_db()
    supplier = db.execute('SELECT * FROM suppliers WHERE id=?', (supplier_id,)).fetchone()
    if not supplier:
        return jsonify(error='Fornecedor não encontrado.'), 404
    db.execute('UPDATE suppliers SET active=0,updated_at=CURRENT_TIMESTAMP WHERE id=?', (supplier_id,))
    db.execute('INSERT INTO supplier_history(supplier_id,changed_by,old_values,new_values) VALUES(?,?,?,?)',
               (supplier_id, session['uid'], json.dumps({'active': supplier['active']}), json.dumps({'active': 0})))
    audit(db, 'desativar_fornecedor', 'suppliers', supplier_id, {'active': supplier['active']}, {'active': 0})
    commit_with_audit(db)
    return jsonify(ok=True)


@bp.get('/admin/audit')
@require_user
def audit_list():
    if not require_admin():
        return jsonify(error='Sem permissão'), 403
    try:
        before = integer(request.args.get('before', '9223372036854775807'), 'Cursor')
        limit = integer(request.args.get('limit', '50'), 'Limite')
        if not 1 <= limit <= 200 or before <= 0:
            raise ValueError('Cursor ou limite inválido.')
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    rows = get_db().execute(
        '''SELECT a.id,a.action,a.entity,a.entity_id,a.created_at,a.old_values,a.new_values,
                  u.username AS actor
           FROM audit_logs a LEFT JOIN users u ON u.id=a.user_id
           WHERE a.id<? ORDER BY a.id DESC LIMIT ?''', (before, limit + 1)
    ).fetchall()
    return jsonify(items=[dict(row) for row in rows[:limit]],
                   next_cursor=rows[limit-1]['id'] if len(rows)>limit else None)
