"""Shared business input validation. All money is parsed as Decimal strings."""
from decimal import Decimal, InvalidOperation
from unicodedata import normalize, combining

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
    'ajuste_mossoro': ('Comercial', 'Ajuste Mossoró', '0.20'),
}

def normalized_name(value: str) -> str:
    return ''.join(c for c in normalize('NFKD', value.strip().casefold()) if not combining(c))

def parse_decimal(value, field: str) -> Decimal:
    try:
        if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)) or len(str(value)) > 128:
            raise InvalidOperation
        number = Decimal(str(value))
        if not number.is_finite() or abs(number.as_tuple().exponent) > 128:
            raise InvalidOperation
        if number and not -18 <= number.adjusted() <= 18:
            raise InvalidOperation
        return number
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError(f'{field} deve ser decimal válido.') from None

def integer(value, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise ValueError(f'{field} deve ser inteiro.')
    try:
        return int(value)
    except ValueError:
        raise ValueError(f'{field} deve ser inteiro.') from None

def bounded_decimal(value, field, minimum, maximum):
    number = parse_decimal(value, field)
    if not Decimal(str(minimum)) <= number <= Decimal(str(maximum)):
        raise ValueError(f'{field} deve estar entre {minimum} e {maximum}.')
    return number

def supplier_amounts(data):
    amounts = [
        str(bounded_decimal(data.get('ipi', '0'), 'IPI', 0, 100)),
        str(bounded_decimal(data.get('simples', '0'), 'Simples', 0, 100)),
        str(bounded_decimal(data.get('freight', '0'), 'Frete/desconto', -100, 100)),
        str(bounded_decimal(data.get('margin_old', '0'), 'Margem antiga', 0, 1000)),
    ]
    manual = data.get('margin_manual')
    return amounts, None if manual in (None, '') else str(bounded_decimal(manual, 'Margem manual', 0, 1000))

def setting_amount(key, value):
    if key not in PARAMS:
        raise ValueError('Parâmetro desconhecido.')
    number = parse_decimal(value, 'Valor')
    if key.startswith('fator_st_'):
        if number <= 0:
            raise ValueError('Fator deve ser maior que zero.')
    elif not 0 <= number <= 1:
        raise ValueError('Percentual deve estar entre 0 e 1.')
    return number

def validate_settings(settings):
    missing = set(PARAMS) - set(settings)
    if missing:
        raise ValueError('Configuração incompleta. Importe ou configure os parâmetros antes de criar ou finalizar lotes.')
    for key in PARAMS:
        setting_amount(key, settings[key])
    return settings
