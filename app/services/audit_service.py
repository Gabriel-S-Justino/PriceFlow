"""Registra auditoria estruturada no SQLite e em arquivos diários legíveis."""

import json
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from flask import current_app, has_request_context, request, session


FORTALEZA = ZoneInfo('America/Fortaleza')
MONTH_NAMES = (
    'Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho',
    'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro'
)

ACTION_NAMES = {
    'login': 'Entrou no sistema',
    'logout': 'Encerrou a sessão',
    'backup_banco': 'Gerou um backup do banco',
    'criar_atualizacao': 'Criou um lote',
    'enviar_para_analise': 'Enviou lote para análise',
    'finalizar_atualizacao': 'Finalizou um lote',
    'excluir_atualizacao': 'Excluiu um lote',
    'adicionar_linha': 'Adicionou uma linha ao lote',
    'editar_linha': 'Editou uma linha do lote',
    'editar_linha_analise': 'Editou uma linha durante a análise',
    'remover_linha': 'Removeu uma linha do lote',
    'alterar_parametro': 'Alterou um parâmetro global',
    'criar_usuario': 'Cadastrou um usuário',
    'alterar_usuario': 'Alterou um usuário',
    'criar_fornecedor': 'Cadastrou um fornecedor',
    'alterar_fornecedor': 'Alterou um fornecedor',
    'desativar_fornecedor': 'Desativou um fornecedor',
    'recalcular_valores_ausentes': 'Recalculou valores antigos ausentes',
    'importar_fornecedor': 'Importou dados de fornecedor',
    'importar_parametro': 'Importou parâmetro global'
}

ENTITY_NAMES = {
    'users': 'Usuário',
    'suppliers': 'Fornecedor',
    'global_settings': 'Parâmetro global',
    'price_updates': 'Lote',
    'price_update_items': 'Linha do lote',
    'backup': 'Backup'
}

FIELD_NAMES = {
    'title': 'Título', 'reference_date': 'Data de referência',
    'status': 'Status', 'name': 'Nome', 'username': 'Usuário',
    'role': 'Perfil', 'active': 'Ativo', 'origin': 'Origem',
    'ipi': 'IPI', 'simples': 'Simples', 'freight': 'Frete',
    'margin_old': 'Margem anterior', 'margin_manual': 'Margem manual',
    'value': 'Valor', 'reference': 'Referência', 'input_year': 'Ano de entrada',
    'input_obs': 'Observação', 'input_old_cost': 'Custo anterior',
    'input_h_manual': 'Preço unitário manual', 'input_ipi': 'IPI manual',
    'input_z': 'Preço atual atacado', 'input_x': 'Frete atacado',
    'input_y': 'Frete matriz', 'input_aa_manual': 'Preço matriz manual',
    'note_ab': 'Anotações', 'effective_values': 'Preços revisados',
    'AC': 'Sugerido Atacado', 'AD': 'Preço B Atacado',
    'AE': 'Sugerido Matriz', 'AF': 'Preço B Matriz',
    'AG': 'Preço Recife', 'missing_columns': 'Colunas ausentes',
    'finalized_by': 'Finalizado por', 'password_changed': 'Senha alterada',
    'position': 'Posição', 'supplier_id': 'Código do fornecedor',
    'supplier_snapshot': 'Dados do fornecedor registrados',
    'settings_snapshot': 'Parâmetros usados no lote', 'reference_year': 'Ano de referência',
    'version': 'Versão'
}

SENSITIVE_KEYS = {'password', 'password_hash', 'csrf_token', 'token', 'secret'}
_MISSING = object()


def _safe_data(value):
    if isinstance(value, dict):
        return {
            str(key): _safe_data(item)
            for key, item in value.items()
            if str(key).lower() not in SENSITIVE_KEYS
        }
    if isinstance(value, (list, tuple)):
        return [_safe_data(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def _display(value):
    return json.dumps(_safe_data(value), ensure_ascii=False, default=str)


def _change_lines(old, new):
    if old is None and new is None:
        return ['  • Nenhum detalhe adicional.']
    if old is None:
        return [f'  • {FIELD_NAMES.get(str(key), str(key).replace("_", " ").capitalize())}: {_display(value)}'
                for key, value in (new.items() if isinstance(new, dict) else [('Detalhes', new)])]
    if new is None:
        return [f'  • {FIELD_NAMES.get(str(key), str(key).replace("_", " ").capitalize())}: {_display(value)} (removido)'
                for key, value in (old.items() if isinstance(old, dict) else [('Detalhes', old)])]
    if not isinstance(new, dict):
        return [f'  • {_display(old)} → {_display(new)}']

    lines = []
    for key, after in new.items():
        before = old.get(key, _MISSING) if isinstance(old, dict) else _MISSING
        if before is not _MISSING and before == after:
            continue
        label = FIELD_NAMES.get(str(key), str(key).replace('_', ' ').capitalize())
        if isinstance(after, dict) and (before is _MISSING or isinstance(before, dict)):
            lines.extend(_change_lines(before if before is not _MISSING else None, after))
            continue
        before_text = '(novo)' if before is _MISSING else _display(before)
        lines.append(f'  • {label}: {before_text} → {_display(after)}')
    return lines or ['  • Nenhuma diferença de campo informada.']


def _actor(db, user_id, actor_label):
    if actor_label:
        return actor_label
    if user_id is not None:
        user = db.execute(
            'SELECT name, username, role FROM users WHERE id=?', (user_id,)
        ).fetchone()
        if user:
            return f'{user["name"]} (@{user["username"]}, perfil: {user["role"]}, ID: {user_id})'
        return f'Usuário ID {user_id}'
    return 'Usuário não autenticado'


def _append_file(timestamp, content):
    root = Path(current_app.config['AUDIT_LOG_DIR'])
    directory = root / timestamp.strftime('%Y') / MONTH_NAMES[timestamp.month - 1]
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f'{timestamp.strftime("%d")}.log'
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o640)
    try:
        os.write(descriptor, content.encode('utf-8'))
    finally:
        os.close(descriptor)


def record_audit(
    db, action, entity, entity_id, old=None, new=None, *,
    user_id=_MISSING, ip=_MISSING, actor_label=None, timestamp=None
):
    """Persiste um evento no banco e no arquivo diário de auditoria."""
    if user_id is _MISSING:
        user_id = session.get('uid') if has_request_context() else None
    if ip is _MISSING:
        ip = request.remote_addr if has_request_context() else None
    timestamp = timestamp or datetime.now(FORTALEZA)
    safe_old, safe_new = _safe_data(old), _safe_data(new)
    old_json = json.dumps(safe_old, ensure_ascii=False, default=str) if old is not None else None
    new_json = json.dumps(safe_new, ensure_ascii=False, default=str) if new is not None else None
    cur = db.execute(
        '''INSERT INTO audit_logs(
               user_id, action, entity, entity_id, old_values, new_values, ip
           ) VALUES (?, ?, ?, ?, ?, ?, ?)''',
        (user_id, action, entity, str(entity_id), old_json, new_json, ip)
    )

    actor = _actor(db, user_id, actor_label)
    entity_name = ENTITY_NAMES.get(entity, entity or 'Registro')
    action_name = ACTION_NAMES.get(action, action.replace('_', ' ').capitalize())
    timestamp_text = timestamp.strftime('%d/%m/%Y %H:%M:%S %z')
    lines = [
        f'[{timestamp_text}]',
        f'Evento #{cur.lastrowid}',
        f'Usuário: {json.dumps(actor, ensure_ascii=False)}',
        f'Ação: {action_name}',
        f'Registro: {entity_name} #{entity_id}',
        'Alterações:'
    ]
    lines.extend(_change_lines(safe_old, safe_new))
    lines.append(f'Endereço de origem: {ip or "não informado"}')
    lines.append('-' * 72)
    lines.append('')
    db.execute('INSERT INTO audit_outbox(id,event_time,content) VALUES(?,?,?)',
               (cur.lastrowid, timestamp.isoformat(), '\n'.join(lines)))


def flush_pending_audit(db, limit=100):
    """SQLite is authoritative. Retry file delivery after successful commit.

    A crash after append may duplicate an event, identified by its stable ID.
    A failed delivery never invalidates a committed business operation.
    """
    try:
        db.execute('BEGIN IMMEDIATE')
        rows = db.execute('SELECT id,event_time,content FROM audit_outbox ORDER BY id LIMIT ?', (limit,)).fetchall()
        for row in rows:
            _append_file(datetime.fromisoformat(row['event_time']), row['content'])
            db.execute('DELETE FROM audit_outbox WHERE id=?', (row['id'],))
        db.commit()
    except Exception:
        db.rollback()
        current_app.logger.exception('Auditoria de arquivo pendente; registro no banco preservado.')


def commit_with_audit(db):
    db.commit()
    flush_pending_audit(db)
