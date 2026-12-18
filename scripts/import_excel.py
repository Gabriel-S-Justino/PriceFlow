"""Importa cadastros de planilha local privada, com validação atômica."""
import argparse
import json
from decimal import Decimal
from getpass import getuser
from pathlib import Path

from openpyxl import load_workbook
from app import create_app
from app.db import get_db
from app.services.audit_service import record_audit, commit_with_audit
from app.services.validation_service import (
    PARAMS, normalized_name, supplier_amounts, setting_amount, parse_decimal,
)

def read_source(path):
    workbook = load_workbook(path, data_only=True, read_only=True)
    try:
        table = workbook['Tabela-V2']
        config = workbook['Config']
        supplier_header = ('FORNECEDOR', 'ORIGEM', 'IPI', 'SIMPLES', 'FRETE', 'MARGEM', 'MARGEM ANTIGA')
        if next(table.iter_rows(max_row=1, max_col=7, values_only=True)) != supplier_header:
            raise ValueError('Cabeçalho de fornecedores incompatível.')
        config_header = next(config.iter_rows(max_row=1, max_col=3, values_only=True))
        if tuple(config_header[:2]) != ('Categoria', 'Parâmetro'):
            raise ValueError('Cabeçalho de parâmetros incompatível.')
        settings = {}
        labels = {normalized_name(v[1]): k for k,v in PARAMS.items()}
        for row in config.iter_rows(min_row=2, max_col=3, values_only=True):
            category, label, value = row
            if not any(v is not None for v in row):
                continue
            key = labels.get(normalized_name(str(label)))
            if key is None or key in settings:
                raise ValueError(f'Parâmetro desconhecido ou duplicado: {label}.')
            settings[key] = (category, label, str(setting_amount(key, value)))
        if set(settings) != set(PARAMS):
            raise ValueError('Planilha de parâmetros incompleta.')
        suppliers, seen = [], set()
        for row_num,row in enumerate(table.iter_rows(min_row=2,max_col=7,values_only=True), 2):
            name, origin, ipi, simple, freight, margin, old = row
            if not name:
                if not any(v not in (None,'',0) for v in row):
                    continue
                raise ValueError(f'Linha {row_num}: fornecedor sem nome.')
            if not isinstance(name,str) or not name.strip() or len(name)>200 or origin not in ('N','I'):
                raise ValueError(f'Linha {row_num}: nome/origem inválido.')
            key = normalized_name(name)
            if key in seen:
                raise ValueError(f'Linha {row_num}: fornecedor duplicado.')
            seen.add(key)
            numbers, manual = supplier_amounts({
                'ipi': ipi if ipi not in (None,'') else '0',
                'simples': simple if simple not in (None,'') else '0',
                'freight': freight if freight not in (None,'') else '0',
                'margin_old': old if old not in (None,'') else '0',
            })
            if margin not in (None,''):
                actual = parse_decimal(margin, 'Margem')
                expected = Decimal(numbers[3]) * Decimal(settings['fator_margem'][2])
                if abs(actual - expected) > Decimal('0.01'):
                    # A planilha contém a margem efetiva, preserve-a caso difira da derivada.
                    _, manual = supplier_amounts({'margin_manual':actual})
            suppliers.append((name.strip(), origin, *numbers, manual))
        return suppliers, settings
    finally:
        workbook.close()

def import_data(db, path):
    suppliers, settings = read_source(path)
    inserted = updated = 0
    actor = f'Importação de planilha ({getuser()})'
    db.execute('BEGIN IMMEDIATE')
    try:
        existing = {normalized_name(row['name']):dict(row) for row in db.execute('SELECT * FROM suppliers')}
        for name, origin, ipi, simples, freight, margin_old, margin_manual in suppliers:
            new = dict(name=name,origin=origin,ipi=ipi,simples=simples,freight=freight,margin_old=margin_old,margin_manual=margin_manual)
            prev = existing.get(normalized_name(name))
            if prev:
                # Preserve explicit manual override already configured in operational data.
                if prev['margin_manual'] is not None:
                    new['margin_manual'] = prev['margin_manual']
                before = {k:prev[k] for k in new}
                if before != new:
                    db.execute('UPDATE suppliers SET name=?,origin=?,ipi=?,simples=?,freight=?,margin_old=?,margin_manual=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',
                               (*new.values(),prev['id']))
                    record_audit(db,'importar_fornecedor','suppliers',prev['id'],old=before,new=new,actor_label=actor)
                    db.execute('INSERT INTO supplier_history(supplier_id,old_values,new_values) VALUES(?,?,?)',
                               (prev['id'],json.dumps(before),json.dumps(new)))
                updated += 1
            else:
                supplier_id=db.execute('INSERT INTO suppliers(name,origin,ipi,simples,freight,margin_old,margin_manual) VALUES(?,?,?,?,?,?,?)',
                                       tuple(new.values())).lastrowid
                record_audit(db,'importar_fornecedor','suppliers',supplier_id,new=new,actor_label=actor)
                inserted += 1
        for key,(category,name,value) in settings.items():
            prev=db.execute('SELECT id,category,name,value FROM global_settings WHERE key=?',(key,)).fetchone()
            new=dict(category=category,name=name,value=value)
            before={k:prev[k] for k in new} if prev else None
            if before != new:
                db.execute('''INSERT INTO global_settings(category,key,name,value,unit,description)
                              VALUES(?,?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET
                              category=excluded.category,name=excluded.name,value=excluded.value,updated_at=CURRENT_TIMESTAMP''',
                           (category,key,name,value,'fração','Importado da aba Config'))
                record_audit(db,'importar_parametro','global_settings',key,old=before,new=new,actor_label=actor)
                if prev:
                    db.execute('INSERT INTO global_settings_history(setting_id,old_value,new_value) VALUES(?,?,?)',
                               (prev['id'],prev['value'],value))
        commit_with_audit(db)
    except Exception:
        db.rollback()
        raise
    return {'inseridos':inserted,'atualizados':updated,'rejeitados':0,
            'fornecedores':db.execute('SELECT count(*) FROM suppliers').fetchone()[0],
            'parametros':db.execute('SELECT count(*) FROM global_settings').fetchone()[0]}

def run(path):
    app=create_app()
    with app.app_context():
        summary=import_data(get_db(),path)
    print(json.dumps(summary,ensure_ascii=False))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('xlsx', type=Path)
    args=parser.parse_args()
    try:
        run(args.xlsx)
    except (ValueError, KeyError, OSError) as exc:
        parser.exit(1, f'Importação abortada: {exc}\n')
