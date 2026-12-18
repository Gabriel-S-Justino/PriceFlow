from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app
from app.db import get_db
from app.services.validation_service import PARAMS
from werkzeug.security import generate_password_hash


def test_three_status_workflow_and_manager_field_restrictions(tmp_path):
    app = create_app({
        'TESTING': True,
        'DATABASE': str(tmp_path / 'workflow.sqlite'),
        'SECRET_KEY': 'workflow-test-secret',
        'AUDIT_LOG_DIR': str(tmp_path / 'workflow-logs')
    })
    with app.app_context():
        db = get_db()
        for name, role in [('Admin', 'administrador'), ('Operator', 'operador'), ('Manager', 'gerente')]:
            db.execute(
                'INSERT INTO users(name,username,password_hash,role) VALUES(?,?,?,?)',
                (name, name.lower(), generate_password_hash('long-test-password'), role)
            )
        db.execute(
            'INSERT INTO suppliers(name,origin,ipi,simples,freight,margin_old) VALUES(?,?,?,?,?,?)',
            ('Supplier', 'N', '0.05', '0', '0', '0.7')
        )
        db.executemany('INSERT INTO global_settings(key,value) VALUES(?,?)',
                       [(k,v[2]) for k,v in PARAMS.items()])
        db.commit()

    clients = {role: app.test_client() for role in ('admin', 'operator', 'manager')}
    csrf = {}
    for role, client in clients.items():
        result = client.post('/api/login', json={
            'username': role, 'password': 'long-test-password'
        })
        assert result.status_code == 200
        csrf[role] = {'X-CSRFToken': result.get_json()['csrf_token']}

    operator = clients['operator']
    created = operator.post('/api/updates', headers=csrf['operator'], json={
        'title': 'Lote de teste', 'reference_date': '2026-11-03'
    })
    assert created.status_code == 201
    update_id = created.get_json()['id']
    with app.app_context():
        db = get_db()
        status = db.execute('SELECT status FROM price_updates WHERE id=?', (update_id,)).fetchone()[0]
        assert status == 'rascunho'

    inserted = operator.post(f'/api/updates/{update_id}/items', headers=csrf['operator'], json={
        'reference': 'REF-1', 'supplier_id': 1, 'input_old_cost': '10',
        'input_h_manual': '11', 'input_z': '15'
    })
    assert inserted.status_code == 201
    item_id = inserted.get_json()['id']

    # Gerente não edita lote em rascunho.
    denied = clients['manager'].put(f'/api/items/{item_id}', headers=csrf['manager'], json={
        'version': 1, 'note_ab': 'Tentativa'
    })
    assert denied.status_code == 403

    submitted = operator.post(f'/api/updates/{update_id}/submit', headers=csrf['operator'])
    assert submitted.status_code == 200
    with app.app_context():
        db = get_db()
        status = db.execute('SELECT status FROM price_updates WHERE id=?', (update_id,)).fetchone()[0]
        assert status == 'em_analise'

    allowed = clients['manager'].put(f'/api/items/{item_id}', headers=csrf['manager'], json={
        'version': 1, 'note_ab': 'Revisado', 'effective_values': {'AC': '19.90'}
    })
    assert allowed.status_code == 200, allowed.get_json()
    forbidden = clients['manager'].put(f'/api/items/{item_id}', headers=csrf['manager'], json={
        'version': 2, 'input_z': '20'
    })
    assert forbidden.status_code == 409

    finalized = clients['manager'].post(f'/api/updates/{update_id}/finalize', headers=csrf['manager'])
    assert finalized.status_code == 200, finalized.get_json()
    with app.app_context():
        db = get_db()
        status = db.execute('SELECT status FROM price_updates WHERE id=?', (update_id,)).fetchone()[0]
        assert status == 'finalizado'
        saved_price = db.execute(
            "SELECT effective FROM price_update_item_values WHERE item_id=? AND column_code='AC'",
            (item_id,)
        ).fetchone()[0]
        assert saved_price == '19.90'


def test_admin_can_manage_accounts_and_suppliers_and_revoked_role_is_enforced(tmp_path):
    db_path = str(tmp_path / 'admin.sqlite')
    app = create_app({
        'TESTING': True, 'DATABASE': db_path,
        'SECRET_KEY': 'admin-test-secret',
        'AUDIT_LOG_DIR': str(tmp_path / 'admin-logs')
    })
    with app.app_context():
        db = get_db()
        admin_id = db.execute(
            'INSERT INTO users(name,username,password_hash,role) VALUES(?,?,?,?)',
            ('Admin', 'admin', generate_password_hash('long-test-password'), 'administrador')
        ).lastrowid
        db.commit()
    client = app.test_client()
    login = client.post('/api/login', json={'username':'admin','password':'long-test-password'})
    headers = {'X-CSRFToken':login.get_json()['csrf_token']}

    user = client.post('/api/admin/users', headers=headers, json={
        'name':'New Operator','username':'new_operator','password':'another-long-password','role':'operador'
    })
    assert user.status_code == 201, user.get_json()
    user_id = user.get_json()['id']

    supplier = client.post('/api/admin/suppliers', headers=headers, json={
        'name':'New Supplier','origin':'I','ipi':'0.05','simples':'0','freight':'0.1','margin_old':'0.7'
    })
    assert supplier.status_code == 201, supplier.get_json()
    supplier_id = supplier.get_json()['id']
    listed = client.get('/api/admin/suppliers')
    assert any(row['id'] == supplier_id for row in listed.get_json())

    with app.app_context():
        get_db().execute("UPDATE users SET role='gerente' WHERE id=?", (admin_id,))
        get_db().commit()
    # A sessão que perdeu o papel de administrador não conserva privilégios.
    assert client.get('/api/admin/users').status_code == 403


def test_legacy_finalized_status_is_migrated(tmp_path):
    db_path = str(tmp_path / 'legacy.sqlite')
    config = {'TESTING': True, 'DATABASE': db_path, 'SECRET_KEY': 'migration-secret', 'AUDIT_LOG_DIR': str(tmp_path / 'migration-logs')}
    import sqlite3
    legacy = sqlite3.connect(db_path)
    legacy.executescript(Path('database/migrations/001_initial.sql').read_text(encoding='utf-8'))
    legacy.execute("INSERT INTO price_updates(title,reference_date,reference_year,status) VALUES('Old','2025-01-01',2025,'finalizada')")
    legacy.commit()
    legacy.close()

    migrated_app = create_app(config)
    with migrated_app.app_context():
        status = get_db().execute('SELECT status FROM price_updates').fetchone()[0]
        assert status == 'finalizado'
