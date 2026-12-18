"""PriceFlow — módulo dashboard."""
from app.db import get_db
from app.routes.api_common import bp
from app.routes.auth import require_user
from flask import jsonify
from flask import session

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
