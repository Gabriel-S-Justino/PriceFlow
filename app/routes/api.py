from flask import (
    Blueprint, request, jsonify, session,
    send_file, current_app
)
from app.db import get_db
from app.routes.auth import require_user
from app.services.calculation_service import calcular_linha

from decimal import Decimal, InvalidOperation
import json
import io
from datetime import datetime, timezone
from pathlib import Path
from copy import copy

from openpyxl import load_workbook
from openpyxl.formatting.formatting import ConditionalFormattingList
from werkzeug.security import generate_password_hash
from app.services.audit_service import record_audit


bp = Blueprint('api', __name__, url_prefix='/api')


PARAMS = {
    'fator_margem': ('Comercial', 'Fator Margem', '0.724'),
    'acrescimo_matriz': ('Comercial', 'Acréscimo Matriz', '0.08'),
    'acrescimo_preco_b': ('Comercial', 'Acréscimo Preço B', '0.10'),
    'icms_atacado_nacional': ('Fiscal', 'ICMS Atacado Nacional', '0.1313'),
    'icms_atacado_importado': ('Fiscal', 'ICMS Atacado Importado', '0.1489'),
    'icms_mb_nacional': ('Fiscal', 'ICMS M/B Nacional', '0.21'),
    'icms_mb_importado': ('Fiscal', 'ICMS M/B Importado', '0.24'),
    'icms_recife': ('Fiscal', 'ICMS Recife', '0.205'),
    'credito_nacional': ('Fiscal', 'Crédito Nacional', '0.07'),
    'credito_importado': ('Fiscal', 'Crédito Importado', '0.04'),
    'fator_st_nacional': ('Fiscal', 'Fator ST Nacional', '2.0095'),
    'fator_st_importado': ('Fiscal', 'Fator ST Importado', '2.0743'),
    'preco_recife': ('Comercial', 'Preço Recife', '0.12'),
    'ajuste_mossoro': ('Comercial', 'Ajuste Mossoró', '0.20')
}


# Colunas calculadas pela função calcular_linha.
CALCULATED_COLUMNS = (
    'H', 'I', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q',
    'R', 'S', 'T', 'U', 'V', 'W', 'AA', 'AC', 'AD',
    'AE', 'AF', 'AG'
)


def params(db):
    return {
        row['key']: row['value']
        for row in db.execute(
            'SELECT key, value FROM global_settings'
        )
    }


def json_object():
    """Retorna somente corpos JSON do tipo objeto; demais formas são inválidas."""
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else None


def validate_text_fields(data, limits):
    for field, maximum in limits.items():
        value = data.get(field)
        if value is not None and not isinstance(value, str):
            raise ValueError(f'{field} deve ser texto.')
        if isinstance(value, str) and len(value) > maximum:
            raise ValueError(f'{field} excede o limite de {maximum} caracteres.')


def get_valid_supplier(db, supplier_id):
    """Retorna fornecedor ativo ou None quando não informado."""
    if supplier_id in (None, ''):
        return None

    try:
        supplier_id = int(supplier_id)
    except (TypeError, ValueError):
        raise ValueError('Código de fornecedor inválido.')

    row = db.execute(
        'SELECT * FROM suppliers WHERE id=? AND active=1',
        (supplier_id,)
    ).fetchone()

    if not row:
        raise ValueError(
            'Fornecedor inexistente ou inativo. '
            'Selecione um fornecedor válido.'
        )

    return row


def parse_decimal(value, field):
    try:
        if len(str(value)) > 128:
            raise InvalidOperation
        number = Decimal(str(value))

        if not number.is_finite():
            raise InvalidOperation
        if number and (number.adjusted() > 18 or number.adjusted() < -18):
            raise InvalidOperation

        return number

    except (InvalidOperation, ValueError, TypeError):
        raise ValueError(f'{field} deve ser decimal válido.')


def normalize_decimal_fields(values):
    """Valida campos decimais sem arredondar valores intermediários."""
    decimal_fields = (
        'input_old_cost',
        'input_h_manual',
        'input_ipi',
        'input_z',
        'input_x',
        'input_y',
        'input_aa_manual'
    )

    for field in decimal_fields:
        if field in values and values[field] not in (None, ''):
            values[field] = str(
                parse_decimal(values[field], field)
            )

    if values.get('input_z') not in (None, ''):
        z = Decimal(values['input_z'])

        if z < 0:
            raise ValueError(
                'Preço atual atacado não pode ser negativo.'
            )

        if max(0, -z.as_tuple().exponent) > 2:
            raise ValueError(
                'Preço atual atacado aceita no máximo duas casas decimais.'
            )

    if values.get('input_x') not in (None, ''):
        x = Decimal(values['input_x'])

        if x < 0 or x >= 100:
            raise ValueError(
                'X deve ser maior ou igual a zero e menor que 100.'
            )

    if values.get('input_ipi') not in (None, ''):
        ipi = Decimal(values['input_ipi'])

        if ipi < 0:
            raise ValueError('IPI não pode ser negativo.')

    return values


def audit(db, action, entity, entity_id, old=None, new=None):
    record_audit(db, action, entity, entity_id, old, new)


def can_view_update(db, update_id):
    """
    Permissão de leitura:
    - Administrador e gerente: todos os lotes.
    - Operador: somente os próprios lotes.
    """
    up = db.execute(
        '''
        SELECT *
        FROM price_updates
        WHERE id=? AND deleted_at IS NULL
        ''',
        (update_id,)
    ).fetchone()

    if not up:
        return None

    role = session.get('role')
    uid = session.get('uid')

    if role in ('administrador', 'gerente'):
        return up

    if up['created_by'] == uid:
        return up

    return False


def can_modify_update(db, update_id):
    """
    Permissão de alteração:
    - Administrador: pode alterar lotes de qualquer usuário.
    - Gerente e operador: somente os próprios lotes.
    """
    up = db.execute(
        '''
        SELECT *
        FROM price_updates
        WHERE id=? AND deleted_at IS NULL
        ''',
        (update_id,)
    ).fetchone()

    if not up:
        return None

    role = session.get('role')
    uid = session.get('uid')

    if role == 'administrador':
        return up

    if role == 'gerente' and up['status'] == 'em_analise':
        return up

    if up['created_by'] == uid:
        return up

    return False


def can_edit_update(up, data=None):
    """Aplica as regras de edição por etapa e papel no servidor."""
    role = session.get('role')
    if up['status'] == 'rascunho':
        return role == 'administrador' or (
            role == 'operador' and up['created_by'] == session.get('uid')
        )
    if up['status'] == 'em_analise':
        if role == 'administrador':
            return True
        if role == 'gerente':
            if not isinstance(data, dict) or not set(data).issubset(
                {'version', 'note_ab', 'effective_values'}
            ):
                return False
            effective_values = data.get('effective_values') or {}
            return isinstance(effective_values, dict) and set(effective_values).issubset(
                {'AC', 'AD', 'AE', 'AF', 'AG'}
            )
    return False


def save_calculated_values(
    db,
    item_id,
    result,
    supplier_ipi=None,
    only_missing=False
):
    """
    Persiste valores calculados e efetivos.

    Quando only_missing=True, não sobrescreve valores existentes.
    Registros antigos ausentes ou sem valor são preenchidos.
    """
    for col in CALCULATED_COLUMNS:

        existing = db.execute(
                '''
                SELECT calculated, effective
                FROM price_update_item_values
                WHERE item_id=? AND column_code=?
                ''',
                (item_id, col)
        ).fetchone()

        if only_missing:
            if (
                existing
                and (
                    existing['calculated'] is not None
                    or existing['effective'] is not None
                )
            ):
                continue

        if col == 'I':
            calculated = supplier_ipi
            effective = result.get('I')
        else:
            calculated = result.get(
                col + '_calculado',
                result.get(col)
            )

            effective = result.get(
                col + '_efetivo',
                result.get(col)
            )

            # Preserva um preço de saída ajustado na etapa de análise.
            if (
                col in ('AC', 'AD', 'AE', 'AF', 'AG')
                and existing
                and existing['effective'] is not None
                and (
                    existing['calculated'] is None
                    or existing['effective'] != existing['calculated']
                )
            ):
                effective = existing['effective']

        db.execute(
            '''
            INSERT INTO price_update_item_values(
                item_id, column_code, calculated, effective
            )
            VALUES (?, ?, ?, ?)
            ON CONFLICT(item_id, column_code)
            DO UPDATE SET
                calculated=excluded.calculated,
                effective=excluded.effective
            ''',
            (
                item_id,
                col,
                str(calculated) if calculated is not None else None,
                str(effective) if effective is not None else None
            )
        )


def recalc(db, item, only_missing=False):
    """Recalcula uma linha e salva os valores calculados e efetivos."""
    update = db.execute(
        'SELECT * FROM price_updates WHERE id=?',
        (item['update_id'],)
    ).fetchone()

    if not update:
        raise ValueError(
            'Atualização vinculada à linha não encontrada.'
        )

    current_supplier = None

    if item['supplier_id']:
        current_supplier = db.execute(
            'SELECT * FROM suppliers WHERE id=?',
            (item['supplier_id'],)
        ).fetchone()

    # Atualização finalizada utiliza o snapshot do fornecedor.
    if (
        item['supplier_snapshot']
        and update['status'] == 'finalizado'
    ):
        current_supplier = json.loads(
            item['supplier_snapshot']
        )

    elif current_supplier:
        current_supplier = dict(current_supplier)

    supplier_ipi = None

    if current_supplier:
        supplier_ipi = current_supplier.get('ipi', 0)

        # IPI manual vale somente para esta linha.
        if item['input_ipi'] not in (None, ''):
            current_supplier = dict(current_supplier)
            current_supplier['ipi'] = item['input_ipi']

    entry = {
        'input_year': item['input_year'],
        'obs': item['input_obs'],
        'old_cost': item['input_old_cost'],
        'h_manual': item['input_h_manual'],
        'z': item['input_z'],
        'x': item['input_x'],
        'y': item['input_y'],
        'aa_manual': item['input_aa_manual']
    }

    settings = json.loads(
        update['settings_snapshot'] or '{}'
    )

    result = calcular_linha(
        entry,
        current_supplier,
        settings,
        update['reference_year']
    )

    save_calculated_values(
        db,
        item['id'],
        result,
        supplier_ipi,
        only_missing=only_missing
    )

    return result


def get_item_values(db, item):
    """Monta valores planos para o frontend e mantém o detalhamento."""
    stored = {
        row['column_code']: {
            'calculated': row['calculated'],
            'effective': row['effective']
        }
        for row in db.execute(
            '''
            SELECT column_code, calculated, effective
            FROM price_update_item_values
            WHERE item_id=?
            ''',
            (item['id'],)
        )
    }

    values = {}

    for code, pair in stored.items():
        values[code] = pair['effective']

    values['H_efetivo'] = stored.get('H', {}).get('effective')
    values['AA_efetivo'] = stored.get('AA', {}).get('effective')

    values['C'] = item.get('supplier_origin')
    values['supplier_name'] = item.get('supplier_name')

    values['reference'] = item.get('reference')
    values['input_year'] = item.get('input_year')
    values['input_obs'] = item.get('input_obs')
    values['input_old_cost'] = item.get('input_old_cost')
    values['input_x'] = item.get('input_x')
    values['input_y'] = item.get('input_y')
    values['input_z'] = item.get('input_z')
    values['Z'] = item.get('input_z')
    values['note_ab'] = item.get('note_ab')

    return values, stored


@bp.get('/dashboard')
@require_user
def dashboard():
    db = get_db()
    role = session.get('role')
    uid = session.get('uid')

    active_suppliers = db.execute(
        'SELECT count(*) FROM suppliers WHERE active=1'
    ).fetchone()[0]

    # Operador visualiza somente seus próprios lotes e respectivas linhas.
    if role == 'operador':
        drafts = db.execute(
            '''
            SELECT count(*) FROM price_updates
            WHERE status='rascunho'
              AND deleted_at IS NULL
              AND created_by=?
            ''',
            (uid,)
        ).fetchone()[0]

        finalized = db.execute(
            '''
            SELECT count(*) FROM price_updates
            WHERE status='finalizado'
              AND deleted_at IS NULL
              AND created_by=?
            ''',
            (uid,)
        ).fetchone()[0]

        in_review = db.execute(
            "SELECT count(*) FROM price_updates WHERE status='em_analise' AND deleted_at IS NULL AND created_by=?",
            (uid,)
        ).fetchone()[0]

        products = db.execute(
            '''
            SELECT count(*)
            FROM price_update_items i
            JOIN price_updates u ON u.id=i.update_id
            WHERE i.deleted_at IS NULL
              AND u.deleted_at IS NULL
              AND u.created_by=?
            ''',
            (uid,)
        ).fetchone()[0]

        total_updates = db.execute(
            '''
            SELECT count(*) FROM price_updates
            WHERE deleted_at IS NULL AND created_by=?
            ''',
            (uid,)
        ).fetchone()[0]

        recent_updates = db.execute(
            '''
            SELECT id, title, reference_date, status
            FROM price_updates
            WHERE deleted_at IS NULL AND created_by=?
            ORDER BY id DESC
            LIMIT 10
            ''',
            (uid,)
        )

    else:
        drafts = db.execute(
            '''
            SELECT count(*) FROM price_updates
            WHERE status='rascunho' AND deleted_at IS NULL
            '''
        ).fetchone()[0]

        finalized = db.execute(
            '''
            SELECT count(*) FROM price_updates
            WHERE status='finalizado' AND deleted_at IS NULL
            '''
        ).fetchone()[0]

        in_review = db.execute(
            "SELECT count(*) FROM price_updates WHERE status='em_analise' AND deleted_at IS NULL"
        ).fetchone()[0]

        products = db.execute(
            '''
            SELECT count(*)
            FROM price_update_items i
            JOIN price_updates u ON u.id=i.update_id
            WHERE i.deleted_at IS NULL AND u.deleted_at IS NULL
            '''
        ).fetchone()[0]

        total_updates = db.execute(
            '''
            SELECT count(*) FROM price_updates
            WHERE deleted_at IS NULL
            '''
        ).fetchone()[0]

        recent_updates = db.execute(
            '''
            SELECT id, title, reference_date, status
            FROM price_updates
            WHERE deleted_at IS NULL
            ORDER BY id DESC
            LIMIT 10
            '''
        )

    return jsonify(
        active_suppliers=active_suppliers,
        suppliers=active_suppliers,
        drafts=drafts,
        in_review=in_review,
        finalized=finalized,
        total_updates=total_updates,
        products=products,
        items=products,
        updates=[dict(row) for row in recent_updates]
    )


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
        value = parse_decimal(data['value'], 'Valor')
    except (KeyError, ValueError) as exc:
        return jsonify(error=str(exc)), 400

    if key.startswith('fator_st_'):
        if value <= 0:
            return jsonify(error='Fator deve ser maior que zero'), 400
    elif not (0 <= value <= 1):
        return jsonify(
            error='Percentual deve estar entre 0 e 1'
        ), 400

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

        db.commit()
        return jsonify(ok=True)

    except Exception:
        db.rollback()
        current_app.logger.exception(
            'Erro ao alterar parâmetro'
        )
        return jsonify(
            error='Erro interno ao alterar parâmetro.'
        ), 500


def require_admin():
    return session.get('role') == 'administrador'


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
    if db.execute(
        'SELECT 1 FROM users WHERE username=? COLLATE NOCASE', (username,)
    ).fetchone():
        return jsonify(error='Esse nome de usuário já está em uso.'), 409
    try:
        cur = db.execute(
            'INSERT INTO users(name,username,password_hash,role) VALUES(?,?,?,?)',
            (name, username, generate_password_hash(password), role)
        )
        audit(db, 'criar_usuario', 'users', cur.lastrowid, new={'name': name, 'username': username, 'role': role})
        db.commit()
        return jsonify(id=cur.lastrowid), 201
    except Exception as exc:
        db.rollback()
        if 'UNIQUE' in str(exc):
            return jsonify(error='Esse nome de usuário já está em uso.'), 409
        current_app.logger.exception('Erro ao criar usuário')
        return jsonify(error='Erro interno ao criar usuário.'), 500


@bp.put('/admin/users/<int:user_id>')
@require_user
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
    db.commit()
    return jsonify(ok=True)


@bp.post('/admin/suppliers')
@require_user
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
    fields = ['ipi', 'simples', 'freight', 'margin_old']
    try:
        numbers = [str(parse_decimal(data.get(field, '0'), field)) for field in fields]
        margin_manual = data.get('margin_manual')
        if margin_manual not in (None, ''):
            margin_manual = str(parse_decimal(margin_manual, 'Margem manual'))
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    db = get_db()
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
        audit(db, action, 'suppliers', supplier_id, old=old_values, new=new_values)
        db.commit()
        return jsonify(id=supplier_id), 201 if action == 'criar_fornecedor' else 200
    except Exception as exc:
        db.rollback()
        if 'UNIQUE' in str(exc):
            return jsonify(error='Já existe um fornecedor com esse nome.'), 409
        current_app.logger.exception('Erro ao salvar fornecedor')
        return jsonify(error='Erro interno ao salvar fornecedor.'), 500


@bp.delete('/admin/suppliers/<int:supplier_id>')
@require_user
def deactivate_admin_supplier(supplier_id):
    if not require_admin():
        return jsonify(error='Sem permissão'), 403
    db = get_db()
    supplier = db.execute('SELECT * FROM suppliers WHERE id=?', (supplier_id,)).fetchone()
    if not supplier:
        return jsonify(error='Fornecedor não encontrado.'), 404
    db.execute('UPDATE suppliers SET active=0,updated_at=CURRENT_TIMESTAMP WHERE id=?', (supplier_id,))
    audit(db, 'desativar_fornecedor', 'suppliers', supplier_id, {'active': supplier['active']}, {'active': 0})
    db.commit()
    return jsonify(ok=True)


@bp.post('/updates')
@require_user
def create_update():
    db = get_db()
    data = json_object()
    if data is None:
        return jsonify(error='Corpo JSON inválido.'), 400

    title = data.get('title')
    reference_date = data.get('reference_date') or data.get('refdate')

    if not isinstance(title, str) or not title.strip() or len(title) > 200:
        return jsonify(error='Título obrigatório com até 200 caracteres.'), 400
    if not isinstance(reference_date, str) or len(reference_date) != 10:
        return jsonify(
            error='Data de referência inválida.'
        ), 400
    title = title.strip()

    try:
        datetime.strptime(reference_date, '%Y-%m-%d')
        reference_year = int(reference_date[:4])
        snapshot = json.dumps(params(db))

        cur = db.execute(
            '''
            INSERT INTO price_updates(
                title, reference_date, reference_year,
                created_by, settings_snapshot
            )
            VALUES (?, ?, ?, ?, ?)
            ''',
            (
                title,
                reference_date,
                reference_year,
                session['uid'],
                snapshot
            )
        )

        audit(
            db,
            'criar_atualizacao',
            'price_updates',
            cur.lastrowid,
            new=data
        )

        db.commit()
        return jsonify(id=cur.lastrowid), 201

    except (ValueError, TypeError):
        db.rollback()
        return jsonify(
            error='Data de referência inválida.'
        ), 400

    except Exception:
        db.rollback()
        current_app.logger.exception(
            'Erro ao criar atualização'
        )
        return jsonify(
            error='Erro interno ao criar atualização.'
        ), 500


@bp.get('/updates')
@require_user
def list_updates():
    db = get_db()

    if session.get('role') in ('administrador', 'gerente'):
        rows = db.execute(
            '''
            SELECT * FROM price_updates
            WHERE deleted_at IS NULL
            ORDER BY id DESC
            '''
        )
    else:
        rows = db.execute(
            '''
            SELECT * FROM price_updates
            WHERE created_by=? AND deleted_at IS NULL
            ORDER BY id DESC
            ''',
            (session['uid'],)
        )

    return jsonify([dict(row) for row in rows])


@bp.delete('/updates/<int:uid>')
@require_user
def delete_update(uid):
    db = get_db()
    up = can_modify_update(db, uid)

    if up is False:
        return jsonify(
            error='Sem permissão para excluir este lote'
        ), 403

    if up is None:
        return jsonify(error='Lote não encontrado'), 404

    # Lotes finalizados: exclusão restrita ao administrador.
    if session.get('role') != 'administrador' and up['status'] != 'rascunho':
        return jsonify(
            error='Apenas administradores podem excluir lotes em análise ou finalizados.'
        ), 403

    try:
        now = datetime.now(timezone.utc).isoformat()

        db.execute(
            'UPDATE price_updates SET deleted_at=? WHERE id=?',
            (now, uid)
        )

        db.execute(
            '''
            UPDATE price_update_items
            SET deleted_at=?, updated_at=CURRENT_TIMESTAMP
            WHERE update_id=? AND deleted_at IS NULL
            ''',
            (now, uid)
        )

        audit(
            db,
            'excluir_atualizacao',
            'price_updates',
            uid,
            old={'title': up['title'], 'status': up['status']}
        )

        db.commit()
        return jsonify(ok=True)

    except Exception:
        db.rollback()
        current_app.logger.exception('Erro ao excluir lote')
        return jsonify(error='Erro interno ao excluir lote.'), 500


@bp.get('/updates/<int:uid>/items')
@require_user
def list_items(uid):
    db = get_db()
    access = can_view_update(db, uid)

    if access is False:
        return jsonify(error='Sem permissão'), 403

    if access is None:
        return jsonify(error='Atualização não encontrada'), 404

    rows = db.execute(
        '''
        SELECT
            i.*,
            s.name AS supplier_name,
            s.origin AS supplier_origin
        FROM price_update_items i
        LEFT JOIN suppliers s ON s.id=i.supplier_id
        WHERE i.update_id=? AND i.deleted_at IS NULL
        ORDER BY i.position
        ''',
        (uid,)
    ).fetchall()

    result = []
    backfilled = False

    required_columns = ('L', 'M', 'V', 'W')

    for row in rows:
        item = dict(row)

        if item['supplier_snapshot']:
            snapshot = json.loads(item['supplier_snapshot'])

            item['supplier_name'] = snapshot.get(
                'name',
                item.get('supplier_name')
            )

            item['supplier_origin'] = snapshot.get(
                'origin',
                item.get('supplier_origin')
            )

        stored_columns = {
            value['column_code']
            for value in db.execute(
                '''
                SELECT column_code
                FROM price_update_item_values
                WHERE item_id=?
                ''',
                (item['id'],)
            ).fetchall()
        }

        missing_columns = [
            col for col in required_columns
            if col not in stored_columns
        ]

        if missing_columns:
            recalc(db, item, only_missing=True)
            audit(
                db,
                'recalcular_valores_ausentes',
                'price_update_items',
                item['id'],
                new={'missing_columns': missing_columns}
            )
            backfilled = True

        item['values'], item['calculated_values'] = get_item_values(
            db,
            item
        )

        result.append(item)

    if backfilled:
        db.commit()

    return jsonify(result)


@bp.post('/updates/<int:uid>/items')
@require_user
def add_item(uid):
    db = get_db()

    try:
        up = can_modify_update(db, uid)

        if up is False:
            return jsonify(error='Sem permissão'), 403

        if up is None:
            return jsonify(
                error='Atualização não encontrada'
            ), 404

        if up['status'] != 'rascunho' or not can_edit_update(up):
            return jsonify(
                error='Somente operadores e administradores podem incluir linhas em rascunhos.'
            ), 409

        data = json_object()
        if data is None:
            return jsonify(error='Corpo JSON inválido.'), 400
        validate_text_fields(data, {
            'reference': 200, 'input_obs': 4000, 'note_ab': 4000
        })

        sr = get_valid_supplier(db, data.get('supplier_id'))
        sid = sr['id'] if sr else None

        snapshot = (
            json.dumps(dict(sr), ensure_ascii=False)
            if sr else None
        )

        values = {
            'input_old_cost': data.get('input_old_cost'),
            'input_h_manual': data.get('input_h_manual'),
            'input_ipi': data.get('input_ipi'),
            'input_z': data.get('input_z'),
            'input_x': data.get('input_x', '0'),
            'input_y': data.get('input_y', '0'),
            'input_aa_manual': data.get('input_aa_manual')
        }

        normalize_decimal_fields(values)

        if data.get('input_year') not in (None, ''):
            try:
                input_year = int(data['input_year'])
            except (TypeError, ValueError):
                raise ValueError('Ano deve ser inteiro.')
            if not 1900 <= input_year <= datetime.now().year + 1:
                raise ValueError('Ano fora do intervalo permitido.')
            data['input_year'] = input_year

        position = db.execute(
            '''
            SELECT COALESCE(MAX(position), 0)+1
            FROM price_update_items
            WHERE update_id=?
            ''',
            (uid,)
        ).fetchone()[0]

        cur = db.execute(
            '''
            INSERT INTO price_update_items(
                update_id, position, supplier_id, supplier_snapshot,
                reference, input_year, input_obs, input_old_cost,
                input_h_manual, input_ipi, input_z, input_x, input_y,
                input_aa_manual, note_ab
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''',
            (
                uid,
                position,
                sid,
                snapshot,
                data.get('reference'),
                data.get('input_year'),
                data.get('input_obs'),
                values['input_old_cost'],
                values['input_h_manual'],
                values['input_ipi'],
                values['input_z'],
                values['input_x'],
                values['input_y'],
                values['input_aa_manual'],
                data.get('note_ab')
            )
        )

        item = db.execute(
            'SELECT * FROM price_update_items WHERE id=?',
            (cur.lastrowid,)
        ).fetchone()

        result = recalc(db, item)

        audit(
            db,
            'adicionar_linha',
            'price_update_items',
            cur.lastrowid,
            new=data
        )

        db.commit()

        return jsonify(
            id=cur.lastrowid,
            version=1,
            calculated=result
        ), 201

    except ValueError as exc:
        db.rollback()
        return jsonify(error=str(exc)), 400

    except Exception:
        db.rollback()
        current_app.logger.exception(
            'Erro ao adicionar linha'
        )
        return jsonify(
            error='Erro interno ao adicionar linha.'
        ), 500


@bp.put('/items/<int:iid>')
@require_user
def edit_item(iid):
    db = get_db()

    try:
        item = db.execute(
            '''
            SELECT * FROM price_update_items
            WHERE id=? AND deleted_at IS NULL
            ''',
            (iid,)
        ).fetchone()

        if not item:
            return jsonify(error='Linha não encontrada'), 404

        up = can_modify_update(db, item['update_id'])

        if up is False:
            return jsonify(error='Sem permissão'), 403

        if up is None:
            return jsonify(
                error='Atualização não encontrada'
            ), 404

        data = json_object()
        if data is None:
            return jsonify(error='Corpo JSON inválido.'), 400
        validate_text_fields(data, {
            'reference': 200, 'input_obs': 4000, 'note_ab': 4000
        })
        if not isinstance(data, dict):
            return jsonify(error='Corpo JSON inválido.'), 400
        if not can_edit_update(up, data):
            return jsonify(
                error='Sem permissão para alterar estes campos nesta etapa.'
            ), 409

        try:
            version = int(data.get('version', -1))
        except (TypeError, ValueError):
            return jsonify(error='Versão inválida'), 400

        if version != item['version']:
            return jsonify(
                error='Conflito de versão',
                current=dict(item)
            ), 409

        old_item = dict(item)

        if session.get('role') == 'gerente':
            effective_values = data.get('effective_values') or {}
            if not effective_values and 'note_ab' not in data:
                return jsonify(error='Nenhum campo permitido para edição.'), 400
            for code, value in effective_values.items():
                try:
                    amount = parse_decimal(value, code)
                    if amount < 0:
                        return jsonify(error=f'{code} não pode ser negativo.'), 400
                    effective_values[code] = str(amount)
                except ValueError as exc:
                    return jsonify(error=str(exc)), 400
            if 'note_ab' in data and not isinstance(data['note_ab'], str):
                return jsonify(error='Anotações devem ser texto.'), 400
            for code, value in effective_values.items():
                db.execute(
                    '''INSERT INTO price_update_item_values(item_id,column_code,calculated,effective)
                       VALUES(?,?,NULL,?) ON CONFLICT(item_id,column_code)
                       DO UPDATE SET effective=excluded.effective''',
                    (iid, code, value)
                )
            vals = {'note_ab': data['note_ab']} if 'note_ab' in data else {}
            vals['version'] = item['version'] + 1
            db.execute(
                'UPDATE price_update_items SET note_ab=COALESCE(?,note_ab), version=?, updated_at=CURRENT_TIMESTAMP WHERE id=?',
                (vals.get('note_ab'), vals['version'], iid)
            )
            audit(db, 'editar_linha_analise', 'price_update_items', iid, old_item, data)
            db.commit()
            return jsonify(version=vals['version'])

        allowed = {
            'supplier_id': 'supplier_id',
            'reference': 'reference',
            'input_year': 'input_year',
            'input_obs': 'input_obs',
            'input_old_cost': 'input_old_cost',
            'input_h_manual': 'input_h_manual',
            'input_ipi': 'input_ipi',
            'input_z': 'input_z',
            'input_x': 'input_x',
            'input_y': 'input_y',
            'input_aa_manual': 'input_aa_manual',
            'note_ab': 'note_ab'
        }

        vals = {
            column: data[key]
            for key, column in allowed.items()
            if key in data
        }

        if 'supplier_id' in vals:
            sr = get_valid_supplier(db, vals['supplier_id'])

            vals['supplier_id'] = sr['id'] if sr else None

            vals['supplier_snapshot'] = (
                json.dumps(dict(sr), ensure_ascii=False)
                if sr else None
            )

        normalize_decimal_fields(vals)

        if (
            'input_year' in vals
            and vals['input_year'] not in (None, '')
        ):
            try:
                vals['input_year'] = int(vals['input_year'])
            except (TypeError, ValueError):
                raise ValueError('Ano deve ser inteiro.')
            if not 1900 <= vals['input_year'] <= datetime.now().year + 1:
                raise ValueError('Ano fora do intervalo permitido.')

        if (
            'input_z' in vals
            and vals['input_z'] not in (None, '')
        ):
            vals['z_entered_by'] = session['uid']
            vals['z_entered_at'] = datetime.now(
                timezone.utc
            ).isoformat()

        vals['version'] = item['version'] + 1

        sets = ', '.join(f'{key}=?' for key in vals)

        db.execute(
            f'''
            UPDATE price_update_items
            SET {sets}, updated_at=CURRENT_TIMESTAMP
            WHERE id=?
            ''',
            (*vals.values(), iid)
        )

        item = db.execute(
            'SELECT * FROM price_update_items WHERE id=?',
            (iid,)
        ).fetchone()

        result = recalc(db, item)

        audit(
            db,
            'editar_linha',
            'price_update_items',
            iid,
            old=old_item,
            new=vals
        )

        db.commit()

        return jsonify(
            version=item['version'],
            calculated=result
        )

    except ValueError as exc:
        db.rollback()
        return jsonify(error=str(exc)), 400

    except Exception:
        db.rollback()
        current_app.logger.exception(
            'Erro ao editar linha'
        )
        return jsonify(
            error='Erro interno ao editar linha.'
        ), 500


@bp.delete('/items/<int:iid>')
@require_user
def delete_item(iid):
    db = get_db()

    try:
        item = db.execute(
            '''
            SELECT * FROM price_update_items
            WHERE id=? AND deleted_at IS NULL
            ''',
            (iid,)
        ).fetchone()

        if not item:
            return jsonify(error='Linha não encontrada'), 404

        up = can_modify_update(db, item['update_id'])

        if up is False:
            return jsonify(error='Sem permissão'), 403

        if up is None:
            return jsonify(error='Atualização não encontrada'), 404

        if up['status'] != 'rascunho' or not can_edit_update(up):
            return jsonify(
                error='Somente operadores e administradores podem excluir linhas de rascunhos.'
            ), 409

        db.execute(
            '''
            UPDATE price_update_items
            SET deleted_at=CURRENT_TIMESTAMP,
                updated_at=CURRENT_TIMESTAMP
            WHERE id=?
            ''',
            (iid,)
        )

        audit(
            db,
            'remover_linha',
            'price_update_items',
            iid,
            old={
                'reference': item['reference'],
                'position': item['position']
            }
        )

        db.commit()
        return jsonify(ok=True)

    except Exception:
        db.rollback()
        current_app.logger.exception('Erro ao excluir linha')
        return jsonify(error='Erro interno ao excluir linha.'), 500


@bp.post('/updates/<int:uid>/submit')
@require_user
def submit_for_review(uid):
    db = get_db()
    up = can_modify_update(db, uid)
    if up is False:
        return jsonify(error='Sem permissão'), 403
    if up is None:
        return jsonify(error='Não encontrada'), 404
    if up['status'] != 'rascunho' or not can_edit_update(up):
        return jsonify(error='Somente operador responsável ou administrador pode enviar o rascunho.'), 409
    db.execute("UPDATE price_updates SET status='em_analise' WHERE id=?", (uid,))
    audit(db, 'enviar_para_analise', 'price_updates', uid, old={'status': 'rascunho'}, new={'status': 'em_analise'})
    db.commit()
    return jsonify(ok=True)


@bp.post('/updates/<int:uid>/finalize')
@require_user
def finalize(uid):
    db = get_db()

    try:
        up = can_modify_update(db, uid)

        if up is False:
            return jsonify(error='Sem permissão'), 403

        if up is None:
            return jsonify(error='Não encontrada'), 404

        if up['status'] != 'em_analise' or session.get('role') not in ('administrador', 'gerente'):
            return jsonify(
                error='Somente administradores e gerentes podem finalizar um lote em análise.'
            ), 409

        items = db.execute(
            '''
            SELECT * FROM price_update_items
            WHERE update_id=? AND deleted_at IS NULL
            ORDER BY position
            ''',
            (uid,)
        ).fetchall()

        if not items:
            return jsonify(
                error='Atualização sem linhas'
            ), 400

        validated = []

        for item in items:
            if not item['supplier_id']:
                return jsonify(
                    error=(
                        'Todas as linhas devem ter fornecedor válido. '
                        f'Linha {item["position"]}.'
                    )
                ), 400

            sr = get_valid_supplier(db, item['supplier_id'])
            validated.append((item, sr))

        # Atualiza snapshots e recalcula antes da finalização.
        for item, sr in validated:
            snapshot = json.dumps(dict(sr), ensure_ascii=False)

            db.execute(
                '''
                UPDATE price_update_items
                SET supplier_snapshot=?,
                    updated_at=CURRENT_TIMESTAMP
                WHERE id=?
                ''',
                (snapshot, item['id'])
            )

            refreshed_item = db.execute(
                'SELECT * FROM price_update_items WHERE id=?',
                (item['id'],)
            ).fetchone()

            recalc(db, refreshed_item)

        db.execute(
            '''
            UPDATE price_updates
            SET status='finalizado',
                finalized_by=?,
                finalized_at=CURRENT_TIMESTAMP
            WHERE id=?
            ''',
            (session['uid'], uid)
        )

        audit(
            db,
            'finalizar_atualizacao',
            'price_updates',
            uid,
            old={'status': up['status']},
            new={'status': 'finalizado', 'finalized_by': session['uid']}
        )

        db.commit()
        return jsonify(ok=True)

    except ValueError as exc:
        db.rollback()
        return jsonify(error=str(exc)), 400

    except Exception:
        db.rollback()
        current_app.logger.exception(
            'Erro ao finalizar atualização'
        )
        return jsonify(
            error='Erro interno ao finalizar atualização.'
        ), 500


@bp.get('/updates/<int:uid>/export')
@require_user
def export(uid):
    db = get_db()
    up = can_view_update(db, uid)

    if up is False:
        return jsonify(error='Sem permissão'), 403

    if up is None:
        return jsonify(
            error='Atualização não encontrada'
        ), 404

    rows = db.execute(
        '''
        SELECT i.*, s.name AS supplier_name, s.origin AS supplier_origin
        FROM price_update_items i
        LEFT JOIN suppliers s ON s.id=i.supplier_id
        WHERE i.update_id=? AND i.deleted_at IS NULL
        ORDER BY i.position
        ''',
        (uid,)
    ).fetchall()

    template_path = (
        Path(current_app.root_path).parent
        / 'source'
        / 'PLANILHA DE CÁLCULOS AUTOMÁTICA - v3.2.2.xlsx'
    )
    if not template_path.is_file():
        current_app.logger.error('Modelo de exportação ausente: %s', template_path)
        return jsonify(error='Modelo da planilha de exportação não encontrado.'), 500

    try:
        wb = load_workbook(template_path)
    except Exception:
        current_app.logger.exception('Falha ao carregar modelo da planilha de exportação')
        return jsonify(error='Não foi possível preparar a planilha de exportação.'), 500

    ws = wb['MODELO-V2']
    template_last_row = 206
    last_data_row = 7 + len(rows)

    # Mantém a aparência da linha final quando lotes ultrapassam a capacidade do modelo.
    if len(rows) > template_last_row - 7:
        final_row_styles = [copy(ws.cell(template_last_row, col)._style) for col in range(1, 34)]
        for col in range(1, 34):
            ws.cell(template_last_row, col)._style = copy(ws.cell(template_last_row - 1, col)._style)
        for row_num in range(template_last_row + 1, last_data_row + 1):
            source_row = template_last_row if row_num == last_data_row else template_last_row - 1
            for col in range(1, 34):
                ws.cell(row_num, col)._style = (
                    copy(final_row_styles[col - 1])
                    if source_row == template_last_row
                    else copy(ws.cell(source_row, col)._style)
                )
            source_height = ws.row_dimensions[source_row].height
            if source_height is not None:
                ws.row_dimensions[row_num].height = source_height

        conditional_rules = [
            (str(conditional_range.sqref),
             [copy(rule) for rule in ws.conditional_formatting[conditional_range]])
            for conditional_range in ws.conditional_formatting
        ]
        ws.conditional_formatting = ConditionalFormattingList()
        for cell_range, rules in conditional_rules:
            if cell_range in ('B8:B206', 'H8:H206'):
                cell_range = cell_range.replace('206', str(last_data_row))
            for rule in rules:
                ws.conditional_formatting.add(cell_range, rule)

        for table in ws.tables.values():
            table.ref = f'A7:AG{last_data_row}'

    ws['G4'] = (
        'ATUALIZAÇÃO DIÁRIA - '
        + datetime.strptime(up['reference_date'], '%Y-%m-%d').strftime('%d/%m/%Y')
    )

    # Limpa fórmulas e exemplos da planilha-base para exportar valores do lote.
    for row_num in range(8, max(template_last_row, last_data_row) + 1):
        for col in range(1, 34):
            ws.cell(row_num, col).value = None

    values_by_item = {}
    for value_row in db.execute(
        '''SELECT v.item_id, v.column_code, v.effective
           FROM price_update_item_values v
           JOIN price_update_items i ON i.id=v.item_id
           WHERE i.update_id=? AND i.deleted_at IS NULL''',
        (uid,)
    ):
        values_by_item.setdefault(value_row['item_id'], {})[
            value_row['column_code']
        ] = value_row['effective']

    text_columns = {'A', 'B', 'C', 'D', 'F', 'AB'}
    for n, item_row in enumerate(rows, 1):
        item = dict(item_row)
        supplier_snapshot = (
            json.loads(item['supplier_snapshot'])
            if item['supplier_snapshot'] else {}
        )
        supplier_data = (
            supplier_snapshot
            if up['status'] == 'finalizado' and supplier_snapshot
            else {'name': item['supplier_name'], 'origin': item['supplier_origin']}
        )
        values = {
            'A': f'{n:02d}',
            'B': item['reference'],
            'C': supplier_data.get('origin'),
            'D': supplier_data.get('name'),
            'E': item['input_year'],
            'F': item['input_obs'],
            'G': item['input_old_cost'],
            'X': item['input_x'],
            'Y': item['input_y'],
            'Z': item['input_z'],
            'AB': item['note_ab'],
            **values_by_item.get(item['id'], {})
        }

        for code, value in values.items():
            if value in (None, ''):
                continue
            cell = ws[f'{code}{7 + n}']
            if code in text_columns:
                cell.value = str(value)
                cell.data_type = 's'
            elif code == 'E':
                cell.value = int(value)
            else:
                cell.value = Decimal(str(value))

    # O arquivo exportado contém a aba operacional; cadastros e parâmetros ficam fora.
    for sheet in list(wb.worksheets):
        if sheet is not ws:
            wb.remove(sheet)
    wb.active = 0
    wb.defined_names.clear()

    bio = io.BytesIO()
    wb.save(bio)
    bio.seek(0)

    safe = ''.join(
        ch for ch in up['title']
        if ch.isalnum() or ch in '-_'
    )[:50] or 'atualizacao'

    return send_file(
        bio,
        as_attachment=True,
        download_name=(
            f"priceflow_{up['reference_date']}_{safe}.xlsx"
        ),
        mimetype=(
            'application/vnd.openxmlformats-officedocument.'
            'spreadsheetml.sheet'
        )
    )
