"""PriceFlow — módulo access_policy."""
from flask import session

def can_view_update(db, update_id):
    """
    Permissão de leitura:
    - Administrador e gerente: todos os lotes.
    - Operador: somente os próprios lotes.
    """
    up = db.execute(
        '''
        SELECT *
        FROM price_updates
        WHERE id=? AND deleted_at IS NULL
        ''',
        (update_id,)
    ).fetchone()

    if not up:
        return None

    role = session.get('role')
    uid = session.get('uid')

    if role in ('administrador', 'gerente'):
        return up

    if up['created_by'] == uid:
        return up

    return False


def can_modify_update(db, update_id):
    """
    Permissão de alteração:
    - Administrador: pode alterar lotes de qualquer usuário.
    - Gerente e operador: somente os próprios lotes.
    """
    up = db.execute(
        '''
        SELECT *
        FROM price_updates
        WHERE id=? AND deleted_at IS NULL
        ''',
        (update_id,)
    ).fetchone()

    if not up:
        return None

    role = session.get('role')
    uid = session.get('uid')

    if role == 'administrador':
        return up

    if role == 'gerente' and up['status'] == 'em_analise':
        return up

    if up['created_by'] == uid:
        return up

    return False


def can_edit_update(up, data=None):
    """Aplica as regras de edição por etapa e papel no servidor."""
    role = session.get('role')
    if up['status'] == 'rascunho':
        return role == 'administrador' or (
            role == 'operador' and up['created_by'] == session.get('uid')
        )
    if up['status'] == 'em_analise':
        if role == 'administrador':
            return True
        if role == 'gerente':
            if not isinstance(data, dict) or not set(data).issubset(
                {'version', 'note_ab', 'effective_values'}
            ):
                return False
            effective_values = data.get('effective_values') or {}
            return isinstance(effective_values, dict) and set(effective_values).issubset(
                {'AC', 'AD', 'AE', 'AF', 'AG'}
            )
    return False
