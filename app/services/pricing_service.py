"""PriceFlow — módulo pricing_service."""
from app.services.calculation_service import calcular_linha
from app.services.validation_service import validate_settings
from flask import session
import json

CALCULATED_COLUMNS = (
    'H', 'I', 'J', 'K', 'L', 'M', 'N', 'O', 'P', 'Q',
    'R', 'S', 'T', 'U', 'V', 'W', 'AA', 'AC', 'AD',
    'AE', 'AF', 'AG'
)


def register_override(db, item_id, column, old_value, new_value):
    if old_value != new_value:
        db.execute(
            '''INSERT INTO item_overrides(item_id,column_code,old_value,new_value,changed_by)
               VALUES(?,?,?,?,?)''',
            (item_id, column, old_value, new_value, session['uid'])
        )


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
    existing_by_code = {row['column_code']: row for row in db.execute(
        'SELECT column_code, calculated, effective FROM price_update_item_values WHERE item_id=?', (item_id,)
    )}
    for col in CALCULATED_COLUMNS:
        existing = existing_by_code.get(col)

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

    # Todas as etapas usam o mesmo snapshot selecionado para a linha.
    if item['supplier_snapshot']:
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

    settings = validate_settings(json.loads(update['settings_snapshot'] or '{}'))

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


def get_item_values(item, stored):
    """Monta uma linha com resultados já consultados em lote."""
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
