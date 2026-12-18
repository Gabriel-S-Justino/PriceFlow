"""PriceFlow — módulo items."""
from app.db import get_db
from app.routes.api_common import audit
from app.routes.api_common import bp
from app.routes.api_common import get_valid_supplier
from app.routes.api_common import json_object
from app.routes.api_common import normalize_decimal_fields
from app.routes.api_common import validate_text_fields
from app.routes.auth import require_user
from app.services.access_policy import can_edit_update
from app.services.access_policy import can_modify_update
from app.services.access_policy import can_view_update
from app.services.audit_service import commit_with_audit
from app.services.pricing_service import CALCULATED_COLUMNS
from app.services.pricing_service import get_item_values
from app.services.pricing_service import recalc
from app.services.pricing_service import register_override
from app.services.transaction_service import consistent_read
from app.services.transaction_service import transactional_write
from app.services.validation_service import integer
from app.services.validation_service import parse_decimal
from datetime import datetime
from datetime import timezone
from flask import current_app
from flask import jsonify
from flask import session
import json

@bp.get('/updates/<int:uid>/items')
@require_user
@consistent_read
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
    by_item = {}
    for value in db.execute(
        '''SELECT v.* FROM price_update_item_values v
           JOIN price_update_items i ON i.id=v.item_id
           WHERE i.update_id=? AND i.deleted_at IS NULL''', (uid,)
    ):
        by_item.setdefault(value['item_id'], {})[value['column_code']] = {
            'calculated': value['calculated'], 'effective': value['effective']
        }
    for row in rows:
        item = dict(row)
        if item['supplier_snapshot']:
            snapshot = json.loads(item['supplier_snapshot'])
            item['supplier_name'] = snapshot.get('name', item['supplier_name'])
            item['supplier_origin'] = snapshot.get('origin', item['supplier_origin'])
        stored = by_item.get(item['id'], {})
        item['values'], item['calculated_values'] = get_item_values(item, stored)
        item['calculation_incomplete'] = any(col not in stored for col in CALCULATED_COLUMNS)
        result.append(item)
    return jsonify(result)


@bp.post('/updates/<int:uid>/items')
@require_user
@transactional_write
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
                input_year = integer(data['input_year'], 'Ano')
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
                input_aa_manual, note_ab, z_entered_by, z_entered_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                data.get('note_ab'),
                session['uid'] if values['input_z'] not in (None, '') else None,
                datetime.now(timezone.utc).isoformat() if values['input_z'] not in (None, '') else None
            )
        )

        item = db.execute(
            'SELECT * FROM price_update_items WHERE id=?',
            (cur.lastrowid,)
        ).fetchone()

        result = recalc(db, item)
        for column, field in (('H','input_h_manual'), ('AA','input_aa_manual')):
            if item[field] not in (None, ''):
                register_override(db, item['id'], column, None, item[field])

        audit(
            db,
            'adicionar_linha',
            'price_update_items',
            cur.lastrowid,
            new={key: item[key] for key in item.keys() if key.startswith('input_') or key in ('reference', 'supplier_id', 'note_ab', 'z_entered_by', 'z_entered_at')}
        )

        commit_with_audit(db)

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
@transactional_write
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
            version = integer(data.get('version', -1), 'Versão')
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
            previous = {}
            for code, value in effective_values.items():
                existing = db.execute(
                    'SELECT calculated,effective FROM price_update_item_values WHERE item_id=? AND column_code=?',
                    (iid, code)
                ).fetchone()
                if not existing:
                    return jsonify(error='Valores incompletos; recalcule a linha.'), 409
                previous[code] = existing['effective']
                try:
                    amount = None if value in (None, '') else parse_decimal(value, code)
                    if amount is not None and amount < 0:
                        return jsonify(error=f'{code} não pode ser negativo.'), 400
                except ValueError as exc:
                    return jsonify(error=str(exc)), 400
                new_value = existing['calculated'] if amount is None else str(amount)
                effective_values[code] = new_value
                register_override(db, iid, code, existing['effective'], new_value)
                db.execute('UPDATE price_update_item_values SET effective=? WHERE item_id=? AND column_code=?',
                           (new_value, iid, code))
            if 'note_ab' in data and not isinstance(data['note_ab'], str):
                return jsonify(error='Anotações devem ser texto.'), 400
            vals = {'note_ab': data['note_ab']} if 'note_ab' in data else {}
            vals['version'] = item['version'] + 1
            changed = db.execute(
                'UPDATE price_update_items SET note_ab=COALESCE(?,note_ab), version=version+1, updated_at=CURRENT_TIMESTAMP WHERE id=? AND version=? AND deleted_at IS NULL',
                (vals.get('note_ab'), iid, version)
            )
            if changed.rowcount != 1:
                db.rollback()
                return jsonify(error='Conflito de versão'), 409
            audit(db, 'editar_linha_analise', 'price_update_items', iid,
                  {'note_ab': old_item['note_ab'], 'effective_values': previous},
                  {'note_ab': vals.get('note_ab', old_item['note_ab']), 'effective_values': effective_values})
            commit_with_audit(db)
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
            requested = vals['supplier_id']
            requested = None if requested in (None, '') else integer(requested, 'Código de fornecedor')
            if requested == item['supplier_id'] and item['supplier_snapshot']:
                vals['supplier_id'] = requested
            else:
                sr = get_valid_supplier(db, requested)
                vals['supplier_id'] = sr['id'] if sr else None
                vals['supplier_snapshot'] = json.dumps(dict(sr), ensure_ascii=False) if sr else None

        normalize_decimal_fields(vals)

        if (
            'input_year' in vals
            and vals['input_year'] not in (None, '')
        ):
            try:
                vals['input_year'] = integer(vals['input_year'], 'Ano')
            except (TypeError, ValueError):
                raise ValueError('Ano deve ser inteiro.')
            if not 1900 <= vals['input_year'] <= datetime.now().year + 1:
                raise ValueError('Ano fora do intervalo permitido.')

        if 'input_z' in vals and vals['input_z'] != item['input_z']:
            present = vals['input_z'] not in (None, '')
            vals['z_entered_by'] = session['uid'] if present else None
            vals['z_entered_at'] = datetime.now(timezone.utc).isoformat() if present else None

        vals['version'] = item['version'] + 1

        sets = ', '.join(f'{key}=?' for key in vals)

        changed = db.execute(
            f'''
            UPDATE price_update_items
            SET {sets}, updated_at=CURRENT_TIMESTAMP
            WHERE id=? AND version=? AND deleted_at IS NULL
            ''',
            (*vals.values(), iid, version)
        )
        if changed.rowcount != 1:
            db.rollback()
            return jsonify(error='Conflito de versão'), 409

        item = db.execute(
            'SELECT * FROM price_update_items WHERE id=?',
            (iid,)
        ).fetchone()

        result = recalc(db, item)
        for column, field in (('H','input_h_manual'), ('AA','input_aa_manual')):
            if field in vals:
                register_override(db, iid, column, old_item[field] or None, item[field] or None)

        audit(
            db,
            'editar_linha',
            'price_update_items',
            iid,
            old=old_item,
            new=vals
        )

        commit_with_audit(db)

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
@transactional_write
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

        commit_with_audit(db)
        return jsonify(ok=True)

    except Exception:
        db.rollback()
        current_app.logger.exception('Erro ao excluir linha')
        return jsonify(error='Erro interno ao excluir linha.'), 500
