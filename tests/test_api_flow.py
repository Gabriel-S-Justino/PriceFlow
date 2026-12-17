import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from datetime import datetime
import json
from io import BytesIO
from app import create_app
from app.db import get_db
from app.services.validation_service import PARAMS
from openpyxl import load_workbook
from werkzeug.security import generate_password_hash

def test_api_full_flow(tmp_path):
    db_path = str(tmp_path / "test_flow.sqlite")
    app = create_app({
        'TESTING': True,
        'DATABASE': db_path,
        'SECRET_KEY': 'test-secret-key-for-flow',
        'AUDIT_LOG_DIR': str(tmp_path / 'logs')
    })

    with app.app_context():
        db = get_db()
        # Inserir usuário de teste
        db.execute(
            "INSERT INTO users(name, username, password_hash, role) VALUES(?, ?, ?, 'administrador')",
            ('Test Admin', 'admin_test', generate_password_hash('admin123456'))
        )
        # Inserir fornecedor
        db.execute(
            "INSERT INTO suppliers(name, origin, ipi, simples, freight, margin_old) VALUES(?, ?, ?, ?, ?, ?)",
            ('Fornecedor Alpha', 'N', '5.0', '0.0', '10.0', '70.0')
        )
        db.executemany('INSERT INTO global_settings(key,value) VALUES(?,?)',
                       [(k,v[2]) for k,v in PARAMS.items()])
        db.commit()

    client = app.test_client()

    # 0. Healthcheck & Security Headers
    res = client.get('/health')
    assert res.status_code == 200, res.get_json()
    assert res.get_json() == {'status': 'ok'}
    assert 'environment' not in res.get_json()
    assert res.headers.get('X-Content-Type-Options') == 'nosniff'
    assert res.headers.get('X-Frame-Options') == 'DENY'
    assert 'default-src' in res.headers.get('Content-Security-Policy', '')

    # 1. Login
    res = client.post('/api/login', json={'username': 'admin_test', 'password': 'admin123456'})
    assert res.status_code == 200, res.get_json()
    auth_data = res.get_json()
    csrf_token = auth_data['csrf_token']
    assert csrf_token is not None
    headers = {'X-CSRFToken': csrf_token}

    # 2. Check /api/me
    res = client.get('/api/me')
    assert res.status_code == 200
    me_data = res.get_json()
    assert me_data['username'] == 'admin_test'
    assert me_data['csrf_token'] == csrf_token

    # 3. Dashboard
    res = client.get('/api/dashboard')
    assert res.status_code == 200
    dash = res.get_json()
    assert dash['active_suppliers'] == 1
    assert dash['total_updates'] == 0

    # 4. Criar atualização de preços
    res = client.post('/api/updates', headers=headers, json={
        'title': 'Atualização Teste Maio',
        'reference_date': '2026-05-15'
    })
    assert res.status_code == 201, res.get_json()
    update_id = res.get_json()['id']

    # 5. Listar atualizações
    res = client.get('/api/updates')
    assert res.status_code == 200
    updates = res.get_json()
    assert len(updates) == 1
    assert updates[0]['id'] == update_id

    # 6. Adicionar item à atualização
    res = client.post(f'/api/updates/{update_id}/items', headers=headers, json={
        'reference': 'REF-001',
        'supplier_id': 1,
        'input_year': 2025,
        'input_obs': '',
        'input_old_cost': '100.00',
        'input_h_manual': '110.00',
        'input_ipi': '5.0',
        'input_z': '160.00',
        'input_x': '0',
        'input_y': '0',
        'input_aa_manual': '',
        'note_ab': 'Teste de linha'
    })
    assert res.status_code == 201, res.get_json()
    item_id = res.get_json()['id']

    # 7. Listar itens
    res = client.get(f'/api/updates/{update_id}/items')
    assert res.status_code == 200
    items = res.get_json()
    assert len(items) == 1
    assert items[0]['reference'] == 'REF-001'

    # 8. Editar item
    res = client.put(f'/api/items/{item_id}', headers=headers, json={
        'version': items[0]['version'],
        'reference': 'REF-001-EDIT',
        'supplier_id': 1,
        'input_z': '170.00'
    })
    assert res.status_code == 200, res.get_json()

    # 8a. Exportar usando o formato original da aba MODELO-V2.
    res = client.get(f'/api/updates/{update_id}/export')
    assert res.status_code == 200
    exported = load_workbook(BytesIO(res.data), data_only=False)
    assert exported.sheetnames == ['MODELO-V2', 'Informados']
    exported_sheet = exported['MODELO-V2']
    assert {'F1:AC1', 'G4:V4', 'AC5:AG5'} <= {
        str(merged) for merged in exported_sheet.merged_cells.ranges
    }
    assert exported_sheet['G4'].value == 'ATUALIZAÇÃO DIÁRIA - 15/05/2026'
    assert exported_sheet['A7'].value == 'Nº'
    assert exported_sheet['A8'].value == '01'
    assert exported_sheet['B8'].value == 'REF-001-EDIT'
    assert exported_sheet['C8'].value == 'N'
    assert exported_sheet['D8'].value == 'Fornecedor Alpha'
    assert exported_sheet['G8'].value == 100
    assert exported_sheet['H8'].value == 110
    assert exported_sheet['Z8'].value == 170
    assert exported_sheet['AB8'].value == 'Teste de linha'
    assert exported_sheet['AC9'].value is None
    assert exported_sheet['B8'].number_format == '@'
    assert exported_sheet['AC8'].number_format == '#,##0.00'
    assert exported_sheet.tables['CalculoDePrecos'].ref == 'A7:AG206'


    # 9. Soft-delete item
    res = client.delete(f'/api/items/{item_id}', headers=headers)
    assert res.status_code == 200, res.get_json()

    # Verificar que lista não contém o item excluído
    res = client.get(f'/api/updates/{update_id}/items')
    assert res.status_code == 200
    assert len(res.get_json()) == 0

    # 10. Excluir lote (DELETE /api/updates/<id>)
    res = client.delete(f'/api/updates/{update_id}', headers=headers)
    assert res.status_code == 200, res.get_json()

    # Verificar que lista de atualizações não contém mais o lote excluído
    res = client.get('/api/updates')
    assert res.status_code == 200
    assert len(res.get_json()) == 0

    # Verificar que acessar os itens do lote excluído retorna 404
    res = client.get(f'/api/updates/{update_id}/items')
    assert res.status_code == 404

    # 11. Logout
    res = client.post('/api/logout', headers=headers)
    assert res.status_code == 200

    daily_logs = list((tmp_path / 'logs').glob('*/*/*.log'))
    assert len(daily_logs) == 1
    log_content = daily_logs[0].read_text(encoding='utf-8')
    assert 'Entrou no sistema' in log_content
    assert 'Criou um lote' in log_content
    assert 'Adicionou uma linha ao lote' in log_content
    assert 'Encerrou a sessão' in log_content

    print("All API integration tests passed successfully!")


def test_export_extends_model_when_batch_exceeds_template_capacity(tmp_path):
    app = create_app({
        'TESTING': True,
        'DATABASE': str(tmp_path / 'large_export.sqlite'),
        'SECRET_KEY': 'large-export-test-secret',
        'AUDIT_LOG_DIR': str(tmp_path / 'large-export-logs')
    })
    with app.app_context():
        db = get_db()
        db.execute(
            'INSERT INTO users(name,username,password_hash,role) VALUES(?,?,?,?)',
            ('Admin', 'admin_export', generate_password_hash('long-export-password'), 'administrador')
        )
        db.executemany('INSERT INTO global_settings(key,value) VALUES(?,?)',
                       [(k,v[2]) for k,v in PARAMS.items()])
        db.commit()

    client = app.test_client()
    login = client.post('/api/login', json={
        'username': 'admin_export', 'password': 'long-export-password'
    })
    assert login.status_code == 200
    headers = {'X-CSRFToken': login.get_json()['csrf_token']}
    created = client.post('/api/updates', headers=headers, json={
        'title': 'Lote grande', 'reference_date': '2026-11-04'
    })
    assert created.status_code == 201
    update_id = created.get_json()['id']

    with app.app_context():
        get_db().executemany(
            'INSERT INTO price_update_items(update_id,position,reference) VALUES(?,?,?)',
            [(update_id, position, f'REF-{position:03d}') for position in range(1, 201)]
        )
        get_db().commit()

    response = client.get(f'/api/updates/{update_id}/export')
    assert response.status_code == 200
    exported = load_workbook(BytesIO(response.data), data_only=False)
    sheet = exported['MODELO-V2']
    assert sheet.tables['CalculoDePrecos'].ref == 'A7:AG207'
    assert sheet['A207'].value == '200'
    assert sheet['B207'].value == 'REF-200'
    assert sheet['A206'].style_id == sheet['A205'].style_id
    assert sheet['A207'].style_id != sheet['A206'].style_id
    ranges = {str(item.sqref) for item in sheet.conditional_formatting}
    assert 'B8:B207' in ranges
    assert 'H8:H207' in ranges

if __name__ == '__main__':
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as td:
        test_api_full_flow(Path(td))
