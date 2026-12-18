"""PriceFlow — módulo api_common."""
from app.services.audit_service import record_audit
from app.services.validation_service import integer
from app.services.validation_service import parse_decimal
from decimal import Decimal
from flask import Blueprint
from flask import request
from flask import session

bp = Blueprint('api', __name__, url_prefix='/api')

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
        supplier_id = integer(supplier_id, 'Código de fornecedor')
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

    for field in ('input_old_cost', 'input_h_manual', 'input_aa_manual'):
        if values.get(field) not in (None, '') and Decimal(values[field]) < 0:
            raise ValueError(f'{field} não pode ser negativo.')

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

        if not 0 <= ipi <= 100:
            raise ValueError('IPI deve estar entre 0 e 100.')

    if values.get('input_y') not in (None, ''):
        y = Decimal(values['input_y'])
        if not 0 <= y < 100:
            raise ValueError('Y deve estar entre 0 e 100, exclusive.')
    return values


def audit(db, action, entity, entity_id, old=None, new=None):
    record_audit(db, action, entity, entity_id, old, new)


def require_admin():
    return session.get('role') == 'administrador'
