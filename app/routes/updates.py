"""PriceFlow — módulo updates."""
from app.db import get_db
from app.routes.api_common import audit
from app.routes.api_common import bp
from app.routes.api_common import get_valid_supplier
from app.routes.api_common import json_object
from app.routes.api_common import params
from app.routes.auth import require_user
from app.services.access_policy import can_edit_update
from app.services.access_policy import can_modify_update
from app.services.access_policy import can_view_update
from app.services.audit_service import commit_with_audit
from app.services.pricing_service import CALCULATED_COLUMNS
from app.services.transaction_service import transactional_write
from app.services.validation_service import validate_settings
from datetime import datetime
from datetime import timezone
from flask import current_app
from flask import jsonify
from flask import session
import json

@bp.post('/updates')
@require_user
@transactional_write
def create_update():
    if session.get('role') not in ('administrador', 'operador'):
        return jsonify(error='Somente administradores e operadores podem criar lotes.'), 403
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
        try:
            snapshot = json.dumps(validate_settings(params(db)))
        except ValueError as exc:
            return jsonify(error=str(exc)), 409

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
            new={'title': title, 'reference_date': reference_date}
        )

        commit_with_audit(db)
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


@bp.get('/updates/<int:uid>')
@require_user
def update_detail(uid):
    update = can_view_update(get_db(), uid)
    if update is None:
        return jsonify(error='Lote não encontrado'), 404
    if update is False:
        return jsonify(error='Sem permissão'), 403
    return jsonify(dict(update))


@bp.post('/updates/<int:uid>/revision')
@require_user
@transactional_write
def create_revision(uid):
    if session.get('role') not in ('administrador', 'operador'):
        return jsonify(error='Sem permissão para criar revisão'), 403
    db = get_db()
    original = can_view_update(db, uid)
    if original is None:
        return jsonify(error='Lote não encontrado'), 404
    if original is False:
        return jsonify(error='Sem permissão'), 403
    if original['status'] != 'finalizado':
        return jsonify(error='Somente lotes finalizados podem ser revisados.'), 409
    try:
        validate_settings(json.loads(original['settings_snapshot'] or '{}'))
    except ValueError as exc:
        return jsonify(error=str(exc)), 409
    cur = db.execute(
        '''INSERT INTO price_updates(title,reference_date,reference_year,revision_of,created_by,settings_snapshot,engine_version)
           VALUES(?,?,?,?,?,?,?)''',
        ((original['title'][:185] + ' - revisão'), original['reference_date'], original['reference_year'],
         uid, session['uid'], original['settings_snapshot'], original['engine_version'])
    )
    revision = cur.lastrowid
    fields = ('position','supplier_id','supplier_snapshot','reference','input_year','input_obs','input_old_cost',
              'input_h_manual','input_ipi','input_z','z_entered_by','z_entered_at','input_x','input_y','input_aa_manual','note_ab')
    names = ','.join(fields)
    placeholders = ','.join('?' for _ in range(len(fields)+1))
    for item in db.execute('SELECT * FROM price_update_items WHERE update_id=? AND deleted_at IS NULL ORDER BY position', (uid,)).fetchall():
        new_id = db.execute(f'INSERT INTO price_update_items(update_id,{names}) VALUES({placeholders})',
                            (revision, *(item[field] for field in fields))).lastrowid
        db.execute('''INSERT INTO price_update_item_values(item_id,column_code,calculated,effective)
                      SELECT ?,column_code,calculated,effective FROM price_update_item_values WHERE item_id=?''',
                   (new_id, item['id']))
        db.execute('''INSERT INTO item_overrides(item_id,column_code,old_value,new_value,changed_by,changed_at)
                      SELECT ?,column_code,old_value,new_value,changed_by,changed_at FROM item_overrides WHERE item_id=?''',
                   (new_id, item['id']))
    audit(db, 'criar_revisao', 'price_updates', revision, new={'revision_of': uid})
    commit_with_audit(db)
    return jsonify(id=revision), 201


@bp.delete('/updates/<int:uid>')
@require_user
@transactional_write
def delete_update(uid):
    db = get_db()
    up = can_modify_update(db, uid)

    if up is False:
        return jsonify(
            error='Sem permissão para excluir este lote'
        ), 403

    if up is None:
        return jsonify(error='Lote não encontrado'), 404

    if up['status'] == 'finalizado':
        return jsonify(error='Lotes finalizados são imutáveis. Crie uma revisão.'), 409
    if session.get('role') != 'administrador' and up['status'] != 'rascunho':
        return jsonify(
            error='Apenas administradores podem excluir lotes em análise.'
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

        commit_with_audit(db)
        return jsonify(ok=True)

    except Exception:
        db.rollback()
        current_app.logger.exception('Erro ao excluir lote')
        return jsonify(error='Erro interno ao excluir lote.'), 500


@bp.post('/updates/<int:uid>/submit')
@require_user
@transactional_write
def submit_for_review(uid):
    db = get_db()
    up = can_modify_update(db, uid)
    if up is False:
        return jsonify(error='Sem permissão'), 403
    if up is None:
        return jsonify(error='Não encontrada'), 404
    if up['status'] != 'rascunho' or not can_edit_update(up):
        return jsonify(error='Somente operador responsável ou administrador pode enviar o rascunho.'), 409
    db.execute("UPDATE price_updates SET status='em_analise' WHERE id=? AND status='rascunho' AND deleted_at IS NULL", (uid,))
    audit(db, 'enviar_para_analise', 'price_updates', uid, old={'status': 'rascunho'}, new={'status': 'em_analise'})
    commit_with_audit(db)
    return jsonify(ok=True)


@bp.post('/updates/<int:uid>/finalize')
@require_user
@transactional_write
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

        validate_settings(json.loads(up['settings_snapshot'] or '{}'))
        columns_by_item = {}
        for row in db.execute(
            '''SELECT v.item_id, v.column_code FROM price_update_item_values v
               JOIN price_update_items i ON i.id=v.item_id
               WHERE i.update_id=? AND i.deleted_at IS NULL''', (uid,)
        ):
            columns_by_item.setdefault(row['item_id'], set()).add(row['column_code'])
        for item in items:
            if not item['supplier_id'] or not item['supplier_snapshot']:
                return jsonify(error=f'Fornecedor não definido na linha {item["position"]}.'), 400
            if not (item['reference'] or '').strip():
                return jsonify(error=f'Referência obrigatória na linha {item["position"]}.'), 400
            get_valid_supplier(db, item['supplier_id'])
            if columns_by_item.get(item['id'], set()) != set(CALCULATED_COLUMNS):
                return jsonify(error=f'Valores incompletos na linha {item["position"]}; recalcule antes de finalizar.'), 409

        # Resultados já revisados são congelados sem recalculá-los na finalização.
        db.execute(
            '''
            UPDATE price_updates
            SET status='finalizado',
                finalized_by=?,
                finalized_at=CURRENT_TIMESTAMP
            WHERE id=? AND status='em_analise' AND deleted_at IS NULL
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

        commit_with_audit(db)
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
