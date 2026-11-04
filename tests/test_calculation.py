import importlib.util
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
spec=importlib.util.spec_from_file_location('calculation_service',Path(__file__).parents[1]/'app/services/calculation_service.py')
mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
calc=mod.calcular_linha
P={'fator_margem':'0.724','acrescimo_matriz':'0.08','acrescimo_preco_b':'0.10','icms_atacado_nacional':'0.1313','icms_atacado_importado':'0.1489','icms_mb_nacional':'0.21','icms_mb_importado':'0.24','icms_recife':'0.205','credito_nacional':'0.07','credito_importado':'0.04','fator_st_nacional':'2.0095','fator_st_importado':'2.0743','preco_recife':'0.12'}
CASES=[
 ({'origin':'N','ipi':'6.5','simples':'0','freight':'10','margin_old':'100'},'100','0','150',{'W':'72.40','J':'6.50','K':'106.50','N':'15.38','O':'24.60','P':'41.26','Q':'7.75','R':'132.53','S':'141.75','T':'109.70','U':'158.41','AC':'228.48','AD':'251.33','AE':'246.76','AF':'271.44','AG':'276.38','AA_efetivo':'162.00'}),
 ({'origin':'I','ipi':'0','simples':'0','freight':'12','margin_old':'70'},'250.50','0','400',{'W':'50.68','J':'0.00','K':'250.50','N':'41.78','O':'67.33','P':'109.28','Q':'19.64','R':'322.34','S':'347.89','T':'270.54','U':'389.84','AC':'485.69','AD':'534.26','AE':'524.55','AF':'577.01','AG':'587.50','AA_efetivo':'432.00'}),
 ({'origin':'N','ipi':'0','simples':'0','freight':'0','margin_old':'50'},'80','0','',{'W':'36.20','J':'0.00','K':'80.00','N':'10.50','O':'16.80','P':'27.36','Q':'5.60','R':'90.50','S':'96.80','T':'74.40','U':'107.36','AC':'123.27','AD':'135.59','AE':'133.13','AF':'146.44','AG':'149.10'}),
 ({'origin':'N','ipi':'0','simples':'0','freight':'-38','margin_old':'70'},'100','0','',{'W':'50.68','J':'0.00','K':'100.00','N':'8.14','O':'13.02','P':'18.54','Q':'4.34','R':'70.14','S':'75.02','T':'55.00','U':'80.54','AC':'105.69','AD':'116.26','AE':'114.14','AF':'125.56','AG':'127.84'}),
 ({'origin':'N','ipi':'6.5','simples':'0','freight':'10','margin_old':'100'},'100','5','',{'W':'72.40','J':'6.50','K':'106.50','N':'15.38','O':'24.60','P':'41.26','Q':'7.75','R':'132.53','S':'141.75','T':'109.70','U':'158.41','AC':'240.51','AD':'264.56','AE':'259.75','AF':'285.73','AG':'290.92'}),
 ({'origin':'N','ipi':'3.25','simples':'5','freight':'10','margin_old':'70'},'100','0','',{'W':'50.68','J':'3.25','K':'103.25','N':'14.91','O':'23.85','P':'39.79','Q':'7.72','R':'133.65','S':'142.59','T':'111.51','U':'158.52','AC':'201.38','AD':'221.52','AE':'217.49','AF':'239.24','AG':'243.59'}),
]
def test_reference_cases():
 for supplier,h,x,z,expected in CASES:
  out=calc({'h_manual':h,'x':x,'z':z},supplier,P,2026)
  for col,exp in expected.items():
   assert Decimal(str(out[col])).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)==Decimal(exp),(col,out[col],exp)
def test_h_compound_year_and_case_sensitive_find():
 s={'origin':'N','ipi':0,'simples':0,'freight':0,'margin_old':70}
 out=calc({'old_cost':'100','input_year':2024,'obs':'10% AO ANO'},s,P,2026)
 assert out['H_calculado']==Decimal('130.00')
 assert calc({'old_cost':'100','input_year':2024,'obs':'10% ao ano'},s,P,2026)['H_calculado']==0
 assert calc({'old_cost':'100','obs':'10% AO ANO'},s,P,2026)['H_calculado']==0
def test_manual_h_overrides_but_keeps_calculated():
 s={'origin':'N','ipi':0,'simples':0,'freight':0,'margin_old':70}
 out=calc({'old_cost':'100','input_year':2024,'obs':'10% AO ANO','h_manual':'140'},s,P,2026)
 assert out['H_calculado']==130 and out['H_efetivo']==140
def test_missing_supplier_returns_empty_supplier_dependent_columns():
 out=calc({'z':'100'},None,P,2026)
 assert out['I'] is None and out['W'] is None and out['AC'] is None and out['AA_calculado'] is None
def test_z_is_independent_of_h():
 s={'origin':'N','ipi':0,'simples':0,'freight':0,'margin_old':70}
 a=calc({'h_manual':'100','z':'150'},s,P,2026)
 b=calc({'h_manual':'200','z':'150'},s,P,2026)
 assert a['AA_efetivo']==b['AA_efetivo']==Decimal('162.00')

def test_case_one_full_precision():
 s={'origin':'N','ipi':'6.5','simples':'0','freight':'10','margin_old':'100'}
 out=calc({'h_manual':'100','z':'150','x':'0'},s,P,2026)
 assert out['P']==Decimal('41.259649625')
 assert out['AC']==Decimal('228.484814580')
 assert out['AE']==Decimal('246.76359974640')
 assert out['AG']==Decimal('276.3752317159680')
