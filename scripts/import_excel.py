import argparse, json
from getpass import getuser
from decimal import Decimal
from pathlib import Path
import openpyxl
from app import create_app
from app.db import get_db
from app.services.audit_service import record_audit
KEYS=['fator_margem','acrescimo_matriz','acrescimo_preco_b','icms_atacado_nacional','icms_atacado_importado','icms_mb_nacional','icms_mb_importado','icms_recife','credito_nacional','credito_importado','fator_st_nacional','fator_st_importado','preco_recife','ajuste_mossoro']
def run(path):
 app=create_app({"SECRET_KEY":__import__("os").environ.get("SECRET_KEY","import-only")})
 with app.app_context():
  db=get_db(); wb=openpyxl.load_workbook(path,data_only=True)
  ws=wb['Tabela-V2']; inserted=updated=rejected=0; errors=[]
  for row in ws.iter_rows(min_row=2,max_row=135,values_only=True):
   name,origin,ipi,simple,freight,margin,old=row
   if not name: continue
   try:
    if origin not in ('N','I'): raise ValueError('origem inválida')
    vals=(str(name).strip(),origin,str(Decimal(str(ipi or 0))),str(Decimal(str(simple or 0))),str(Decimal(str(freight or 0))),str(Decimal(str(old or 0))),None)
    before=db.execute('SELECT id,origin,ipi,simples,freight,margin_old FROM suppliers WHERE name=? COLLATE NOCASE',(vals[0],)).fetchone()
    cur=db.execute('INSERT INTO suppliers(name,origin,ipi,simples,freight,margin_old,margin_manual) VALUES(?,?,?,?,?,?,?) ON CONFLICT(name) DO UPDATE SET origin=excluded.origin,ipi=excluded.ipi,simples=excluded.simples,freight=excluded.freight,margin_old=excluded.margin_old',(vals))
    imported={'name':vals[0],'origin':vals[1],'ipi':vals[2],'simples':vals[3],'freight':vals[4],'margin_old':vals[5]}
    previous={key:before[key] for key in ('origin','ipi','simples','freight','margin_old')} if before else None
    if previous is None or any(previous[key] != imported[key] for key in previous):
     record_audit(db,'importar_fornecedor','suppliers',before['id'] if before else cur.lastrowid,old=previous,new=imported,actor_label=f'Importação de planilha ({getuser()})')
    if before: updated+=1
    else: inserted+=1
   except Exception as e: rejected+=1; errors.append(f'{name}: {e}')
  cfg=wb['Config']
  for r in range(2,16):
   category,name,value=[cfg.cell(r,c).value for c in range(1,4)]
   key=KEYS[r-2]
   imported_value=str(Decimal(str(value)))
   before=db.execute('SELECT id,category,name,value FROM global_settings WHERE key=?',(key,)).fetchone()
   db.execute('INSERT INTO global_settings(category,key,name,value,unit,description) VALUES(?,?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET category=excluded.category,name=excluded.name,value=excluded.value',(category,key,name,imported_value,'fração','Importado da aba Config'))
   imported={'category':category,'name':name,'value':imported_value}
   previous={field:before[field] for field in ('category','name','value')} if before else None
   if previous is None or previous != imported:
    record_audit(db,'importar_parametro','global_settings',key,old=previous,new=imported,actor_label=f'Importação de planilha ({getuser()})')
  db.commit()
  summary={'inseridos':inserted,'atualizados':updated,'rejeitados':rejected,'fornecedores':db.execute('SELECT count(*) FROM suppliers').fetchone()[0],'parametros':db.execute('SELECT count(*) FROM global_settings').fetchone()[0]}
  Path('import_errors.log').write_text('\n'.join(errors),encoding='utf-8')
  print(json.dumps(summary,ensure_ascii=False))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('xlsx');run(p.parse_args().xlsx)
