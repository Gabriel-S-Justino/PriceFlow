from decimal import Decimal, getcontext
getcontext().prec = 28
D = lambda x: Decimal(str(x if x not in (None, "") else "0"))
def calcular_linha(entradas, fornecedor, parametros, ano_referencia):
    """Reproduz as fórmulas da MODELO-V2. Retorna calculado e efetivo."""
    e=entradas or {}; p=parametros or {}
    def par(k): return D(p.get(k, 0))
    def val(k): return D(e.get(k))
    result={}
    if not fornecedor:
        for c in ("C","I","J","K","L","M","N","O","P","Q","R","S","T","U","V","W","AA","AC","AD","AE","AF","AG"):
            result[c]=None
        result["H_calculado"]=D(0); result["H_efetivo"]=D(e.get("h_manual")) if e.get("h_manual") not in (None,"") else D(0)
        result["AA_calculado"]=None; result["AA_efetivo"]=D(e.get("aa_manual")) if e.get("aa_manual") not in (None,"") else None
        return result
    origin=fornecedor.get("origin", fornecedor.get("origem"))
    hcalc=D(0)
    obs=e.get("obs") or ""; year=e.get("input_year",e.get("ano"))
    if year not in (None,"") and obs and ("10% AO ANO" in obs or "10%/ANO" in obs):
        hcalc=val("old_cost")*(1+D("0.10")*(D(ano_referencia)-D(year)+1))
    h= D(e.get("h_manual")) if e.get("h_manual") not in (None,"") else hcalc
    ipi=D(fornecedor.get("ipi",0)); freight=D(fornecedor.get("freight",fornecedor.get("frete",0)))
    simples=D(fornecedor.get("simples",0))
    margin_old=D(fornecedor.get("margin_old",fornecedor.get("margem_antiga",0)))
    margin_manual=fornecedor.get("margin_manual")
    margin=D(margin_manual) if margin_manual not in (None,"") else margin_old*par("fator_margem")
    j=h*ipi/100; k=h+j
    base=k*(1+freight/100)
    n=base*(par("icms_atacado_nacional") if origin=="N" else par("icms_atacado_importado"))
    o=base*(par("icms_mb_nacional") if origin=="N" else par("icms_mb_importado"))
    if origin=="I": pp=base*par("fator_st_importado")*par("icms_recife")-h*par("credito_importado")
    else: pp=base*par("fator_st_nacional")*par("icms_recife")-h*par("credito_nacional")
    q=(h+k*freight/100)*D("0.07")
    r=k+k*freight/100+k*simples/100+n
    ss=k+o+(k*freight/100+k*simples/100 if freight!=0 else 0)
    credit=k*(par("credito_nacional") if origin=="N" else par("credito_importado"))
    t=k+k*freight/100+k*simples/100-credit
    u=k+k*freight/100+k*simples/100+pp
    z=val("z")
    aa_calc=z*(1+par("acrescimo_matriz"))
    aa_eff=D(e.get("aa_manual")) if e.get("aa_manual") not in (None,"") else aa_calc
    x=val("x")
    ac= D(0) if margin<=0 else (r*(1+margin/100)/((100-x)/100) if x>0 else r*(1+margin/100))
    ad=ac*(1+par("acrescimo_preco_b")); ae=ac*(1+par("acrescimo_matriz"))
    result.update({
      "C":origin,"H_calculado":hcalc,"H_efetivo":h,"I":ipi,"J":j,"K":k,"L":freight,"M":simples,
      "N":n,"O":o,"P":pp,"Q":q,"R":r,"S":ss,"T":t,"U":u,"V":margin_old,"W":margin,
      "AA_calculado":aa_calc,"AA_efetivo":aa_eff,"AC":ac,"AD":ad,"AE":ae,
      "AF":ae*(1+par("acrescimo_preco_b")),"AG":ae*(1+par("preco_recife"))
    })
    return result
