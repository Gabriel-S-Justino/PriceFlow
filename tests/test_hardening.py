"""Regression tests for the findings from the independent audit."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
import shutil
import sqlite3

import pytest
from openpyxl import load_workbook
from werkzeug.security import generate_password_hash

from app import create_app
from app.db import get_db
from app.services.validation_service import PARAMS
from app.services import audit_service
from scripts.import_excel import import_data

@pytest.fixture
def app(tmp_path):
    a = create_app({'TESTING':True, 'SECRET_KEY':'hardening-test-secret',
                    'DATABASE':str(tmp_path/'test.sqlite'), 'AUDIT_LOG_DIR':str(tmp_path/'logs'),
                    'SESSION_COOKIE_SECURE':False})
    with a.app_context():
        db = get_db()
        for name,role in [('admin','administrador'),('operator','operador'),('manager','gerente'),('outsider','operador')]:
            db.execute('INSERT INTO users(name,username,password_hash,role) VALUES(?,?,?,?)',
                       (name,name,generate_password_hash('test-password-not-real'),role))
        db.execute("INSERT INTO suppliers(name,origin,ipi,simples,freight,margin_old) VALUES('Synthetic supplier','N','5','0','0','50')")
        db.executemany('INSERT INTO global_settings(key,name,value) VALUES(?,?,?)',
                       [(k,v[1],v[2]) for k,v in PARAMS.items()])
        db.commit()
    return a

def login(app,name):
    client = app.test_client()
    r = client.post('/api/login',json={'username':name,'password':'test-password-not-real'})
    assert r.status_code==200, r.json
    return client, {'X-CSRFToken':r.json['csrf_token']}

def create(client,headers):
    r=client.post('/api/updates',headers=headers,json={'title':'Synthetic batch','reference_date':'2026-12-17'})
    assert r.status_code==201, r.json
    return r.json['id']

def item(client,h,batch,**kwargs):
    return client.post(f'/api/updates/{batch}/items',headers=h,json={
        'reference':'TEST','supplier_id':1,'input_h_manual':'100','input_z':'123.45',**kwargs})

def test_concurrent_update_compare_and_swap(app):
    c,h=login(app,'operator'); batch=create(c,h); iid=item(c,h,batch).json['id']
    def worker(price):
        client,headers=login(app,'operator')
        r=client.put(f'/api/items/{iid}',headers=headers,json={'version':1,'input_h_manual':price})
        return r.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(worker,('101','102')))==[200,409]
    row=c.get(f'/api/updates/{batch}/items').json[0]
    assert row['version']==2

def test_concurrent_add_positions_unique(app):
    c,h=login(app,'operator'); batch=create(c,h)
    def worker(n):
        client,headers=login(app,'operator')
        return item(client,headers,batch,reference=f'REF{n}').status_code
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert list(pool.map(worker,range(4)))==[201]*4
    assert [r['position'] for r in c.get(f'/api/updates/{batch}/items').json]==[1,2,3,4]

def test_submit_and_edit_cannot_write_after_review(app):
    c,h=login(app,'operator'); batch=create(c,h); iid=item(c,h,batch).json['id']
    assert c.post(f'/api/updates/{batch}/submit',headers=h).status_code==200
    assert c.put(f'/api/items/{iid}',headers=h,json={'version':1,'input_h_manual':'999'}).status_code==409

def test_z_author_and_override_history(app):
    c,h=login(app,'operator'); batch=create(c,h); iid=item(c,h,batch,input_aa_manual='150').json['id']
    row=c.get(f'/api/updates/{batch}/items').json[0]
    assert row['z_entered_by']==2 and row['z_entered_at']
    date=row['z_entered_at']
    assert c.put(f'/api/items/{iid}',headers=h,json={'version':1,'input_z':'123.45','note_ab':'changed'}).status_code==200
    assert c.get(f'/api/updates/{batch}/items').json[0]['z_entered_at']==date
    with app.app_context():
        history=get_db().execute('SELECT column_code,new_value FROM item_overrides WHERE item_id=? ORDER BY id',(iid,)).fetchall()
        assert [(r[0],r[1]) for r in history]==[('H','100'),('AA','150')]
    x=c.get(f'/api/updates/{batch}/export')
    wb=load_workbook(BytesIO(x.data),data_only=False)
    assert wb['MODELO-V2'].freeze_panes=='A8'
    assert wb['Informados'].max_row==3

@pytest.mark.parametrize('field,value',[
    ('input_h_manual','-1'),('input_old_cost','-1'),('input_aa_manual','-1'),
    ('input_ipi','101'),('input_x','100'),('input_y','100'),('input_z','1.123'),
    ('input_z','NaN'),('supplier_id',True),('input_year',2020.5)
])
def test_invalid_input_rejected(app,field,value):
    c,h=login(app,'operator'); batch=create(c,h)
    assert item(c,h,batch,**{field:value}).status_code==400

def test_no_lot_when_settings_incomplete(app):
    c,h=login(app,'operator')
    with app.app_context():
        db=get_db(); db.execute("DELETE FROM global_settings WHERE key='icms_recife'");db.commit()
    assert c.post('/api/updates',headers=h,json={'title':'invalid','reference_date':'2026-12-17'}).status_code==409

def test_snapshots_match_ui_export_and_finalization(app):
    c,h=login(app,'operator'); ad,ah=login(app,'admin'); m,mh=login(app,'manager')
    batch=create(c,h); iid=item(c,h,batch).json['id']
    before=c.get(f'/api/updates/{batch}/items').json[0]
    changed=ad.put('/api/admin/suppliers/1',headers=ah,json={'name':'Renamed supplier','origin':'I','ipi':'20','simples':'0','freight':'0','margin_old':'100'})
    assert changed.status_code==200
    assert c.put(f'/api/items/{iid}',headers=h,json={'version':1,'supplier_id':1,'note_ab':'same snapshot'}).status_code==200
    after=c.get(f'/api/updates/{batch}/items').json[0]
    assert after['supplier_origin']==before['supplier_origin']=='N'
    assert after['values']['I']==before['values']['I']=='5'
    assert after['values']['AC']==before['values']['AC']
    assert c.post(f'/api/updates/{batch}/submit',headers=h).status_code==200
    assert m.post(f'/api/updates/{batch}/finalize',headers=mh).status_code==200
    final=c.get(f'/api/updates/{batch}/items').json[0]
    assert final['values']['AC']==before['values']['AC']
    wb=load_workbook(BytesIO(c.get(f'/api/updates/{batch}/export').data))
    assert wb.active['C8'].value=='N'
    assert wb.active['I8'].value==5

def test_get_does_not_mutate_history(app):
    c,h=login(app,'operator'); batch=create(c,h); iid=item(c,h,batch).json['id']
    with app.app_context():
        db=get_db();db.execute("DELETE FROM price_update_item_values WHERE item_id=? AND column_code='L'",(iid,));db.commit()
        count=db.execute('SELECT count(*) FROM audit_logs').fetchone()[0]
    assert c.get(f'/api/updates/{batch}/items').json[0]['calculation_incomplete']
    with app.app_context():
        assert get_db().execute("SELECT count(*) FROM price_update_item_values WHERE item_id=? AND column_code='L'",(iid,)).fetchone()[0]==0
        assert get_db().execute('SELECT count(*) FROM audit_logs').fetchone()[0]==count

def test_manager_role_and_revision(app):
    c,h=login(app,'operator'); m,mh=login(app,'manager'); outsider,oh=login(app,'outsider')
    assert m.post('/api/updates',headers=mh,json={'title':'wrong role','reference_date':'2026-12-17'}).status_code==403
    batch=create(c,h); iid=item(c,h,batch).json['id']
    assert outsider.get(f'/api/updates/{batch}/items').status_code==403
    assert c.post(f'/api/updates/{batch}/submit').status_code==400
    assert c.post(f'/api/updates/{batch}/submit',headers=h).status_code==200
    assert m.put(f'/api/items/{iid}',headers=mh,json={'version':1,'effective_values':{'AC':'200.00'}}).status_code==200
    assert m.post(f'/api/updates/{batch}/finalize',headers=mh).status_code==200
    rev=c.post(f'/api/updates/{batch}/revision',headers=h)
    assert rev.status_code==201,rev.json
    details=c.get(f'/api/updates/{rev.json["id"]}').json
    assert details['revision_of']==batch and details['status']=='rascunho'
    assert c.get(f'/api/updates/{rev.json["id"]}/items').json[0]['values']['AC']=='200.00'
    assert c.get(f'/api/updates/{batch}').json['status']=='finalizado'
    ad,ah=login(app,'admin')
    assert ad.delete(f'/api/updates/{batch}',headers=ah).status_code==409

def test_logout_replay_rejected(app):
    c,h=login(app,'operator'); cookie=c.get_cookie('session').value
    assert c.post('/api/logout',headers=h).status_code==200
    copied=app.test_client(); copied.set_cookie('session',cookie)
    assert copied.get('/api/me').status_code==401

def test_outbox_does_not_rollback_business_operation(app,monkeypatch):
    c,h=login(app,'operator')
    def fail(*args): raise OSError('synthetic outage')
    with monkeypatch.context() as m:
        m.setattr(audit_service,'_append_file',fail)
        batch=create(c,h)
        with app.app_context():
            assert get_db().execute('SELECT count(*) FROM audit_outbox').fetchone()[0]>0
    assert c.get(f'/api/updates/{batch}').status_code==200
    with app.app_context():
        audit_service.flush_pending_audit(get_db())
        assert get_db().execute('SELECT count(*) FROM audit_outbox').fetchone()[0]==0

def test_import_demo_idempotent_and_schema_integrity(tmp_path):
    a=create_app({'TESTING':True,'SECRET_KEY':'test','DATABASE':str(tmp_path/'import.sqlite'),'AUDIT_LOG_DIR':str(tmp_path/'logs')})
    with a.app_context():
        db=get_db(); fixture=Path('tests/fixtures/demo.xlsx')
        first=import_data(db,fixture); second=import_data(db,fixture)
        assert first['inseridos']==134 and first['parametros']==14
        assert second['inseridos']==0 and second['fornecedores']==134
        assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        assert not db.execute('PRAGMA foreign_key_check').fetchall()

def test_supplier_bounds_and_audit_permissions(app):
    a,h=login(app,'admin'); o,oh=login(app,'operator')
    data={'name':'Supplier','origin':'N','ipi':'101','simples':'0','freight':'-38','margin_old':'50'}
    assert a.post('/api/admin/suppliers',headers=h,json=data).status_code==400
    data['ipi']='5'
    assert a.post('/api/admin/suppliers',headers=h,json=data).status_code==201
    assert o.get('/api/admin/audit').status_code==403
    assert a.get('/api/admin/audit?limit=1').json['items']

def test_export_text_not_formula_and_headers_dynamic(app):
    a,h=login(app,'admin')
    assert a.post('/api/settings/acrescimo_preco_b',headers=h,json={'value':'0.15'}).status_code==200
    batch=create(a,h); assert item(a,h,batch,reference='=1+1').status_code==201
    wb=load_workbook(BytesIO(a.get(f'/api/updates/{batch}/export').data),data_only=False)
    assert wb.active['B8'].data_type=='s' and wb.active['B8'].value=='=1+1'
    assert '+15%' in wb.active['AD7'].value
    assert wb.active.tables['CalculoDePrecos'].tableColumns[29].name==wb.active['AD7'].value

def test_migration_legacy_preserves_and_enforces_fks(tmp_path):
    path=tmp_path/'legacy.sqlite'
    db=sqlite3.connect(path)
    db.executescript(Path('database/migrations/001_initial.sql').read_text())
    db.execute("INSERT INTO users(name,username,password_hash,role) VALUES('Test','fixture','hash','operador')")
    db.execute("INSERT INTO audit_logs(user_id,action) VALUES(1,'test')")
    db.commit();db.close()
    app=create_app({'TESTING':True,'SECRET_KEY':'test','DATABASE':str(path),'AUDIT_LOG_DIR':str(tmp_path/'logs')})
    with app.app_context():
        d=get_db()
        assert d.execute('SELECT count(*) FROM audit_logs').fetchone()[0]==1
        assert d.execute('PRAGMA foreign_key_list(audit_logs)').fetchone()
        with pytest.raises(sqlite3.IntegrityError):
            d.execute("INSERT INTO audit_logs(user_id,action) VALUES(999,'invalid')")
