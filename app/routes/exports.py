"""PriceFlow — módulo exports."""
from app.db import get_db
from app.routes.api_common import bp
from app.routes.auth import require_user
from app.services.access_policy import can_view_update
from app.services.transaction_service import consistent_read
from copy import copy
from datetime import datetime
from decimal import Decimal
from flask import current_app
from flask import jsonify
from flask import send_file
from flask import session
from openpyxl import load_workbook
from openpyxl.formatting.formatting import ConditionalFormattingList
from pathlib import Path
import io
import json

@bp.get('/updates/<int:uid>/export')
@require_user
@consistent_read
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
        / 'modelo_exportacao.xlsx'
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
            if supplier_snapshot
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

    # Exporte somente a folha operacional e o histórico dos valores informados.
    for sheet in list(wb.worksheets):
        if sheet is not ws:
            wb.remove(sheet)
    wb.active = 0
    wb.defined_names.clear()
    ws.freeze_panes = 'A8'
    settings = json.loads(up['settings_snapshot'] or '{}')
    for cell, label, key in (
        ('AD7','PREÇO B ATACADO','acrescimo_preco_b'),
        ('AE7','PREÇO SUGERIDO MATRIZ','acrescimo_matriz'),
        ('AF7','PREÇO B MATRIZ','acrescimo_preco_b'),
    ):
        if key in settings:
            percent = Decimal(settings[key]) * 100
            formatted = format(percent.normalize(), 'f').replace('.', ',')
            ws[cell] = f'{label} (+{formatted}%)'
    # Alteração dos cabeçalhos precisa também atualizar os nomes das colunas da tabela.
    for table in ws.tables.values():
        for idx in (29, 30, 31):
            table.tableColumns[idx].name = ws.cell(7, idx+1).value

    overrides = wb.create_sheet('Informados')
    overrides.append(['Referência','Coluna','Valor anterior','Valor informado','Autor','Data e hora (UTC)'])
    for entry in db.execute(
        '''SELECT i.reference,o.column_code,o.old_value,o.new_value,u.username,o.changed_at
           FROM item_overrides o JOIN price_update_items i ON i.id=o.item_id
           LEFT JOIN users u ON u.id=o.changed_by WHERE i.update_id=? AND i.deleted_at IS NULL
           ORDER BY i.position,o.id''', (uid,)
    ):
        overrides.append(list(entry))
        for cell in overrides[overrides.max_row]:
            if cell.value is not None:
                cell.data_type = 's'
    overrides.freeze_panes = 'A2'
    current_app.logger.info('Exportação de lote id=%s por usuário id=%s', uid, session.get('uid'))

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
