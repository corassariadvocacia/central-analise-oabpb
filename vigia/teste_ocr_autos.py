"""Testes do ocr_autos.py (py -I teste_ocr_autos.py). Imprime OCR-AUTOS-OK."""
import importlib.util, os, sys, json, subprocess
from pathlib import Path
AQUI = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("ocr_autos", AQUI / "ocr_autos.py")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

BASE = """consta a inscricao ... valor total, atualizado ate a data da inscricao na divida ativa de R$ 3.786,16 (tres mil)
AEA 2018 R$ 400,00 R$ 240,13 R$ 8,00 R$ 138,96 R$ 787,09
AEA 2019 R$ 400,00 R$ 191,46 R$ 8,00 R$ 121,61 R$ 721,07
AEA 2020 R$ 425,00 R$ 151,58 R$ 8,50 R$ 102,70 R$ 687,78
AEA 2021 R$ 425,00 R$ 99,87 R$ 8,50 R$ 51,52 R$ 584,89
AEA 2022 R$ 850,00 R$ 100,30 R$ 17,00 R$ 38,03 R$ 1.005,33
TOTAL R$ 3.786,16
"""
falhas = []
def chk(nome, cond):
    if not cond: falhas.append(nome)

l, t, v = m.parse_tabela(BASE)
chk("5 linhas", len(l) == 5)
chk("total", t == 378616 and v == 378616)
chk("CONFERE", m.avaliar(l, t, v)[0] == "CONFERE")
chk("ipca", sum(x["ipca"] for x in l) == 45282)
# arredondamento de 1 centavo na linha
l2, t2, v2 = m.parse_tabela(BASE.replace("R$ 138,96 R$ 787,09", "R$ 138,97 R$ 787,09"))
chk("ARREDONDAMENTO", m.avaliar(l2, t2, v2)[0] == "CONFERE_ARREDONDAMENTO")
# erro de OCR (virgula perdida) derruba a linha -> TOTAL nao confere
l3, t3, v3 = m.parse_tabela(BASE.replace("R$ 8,50 R$ 51,52", "R$850 R$ 51,52"))
chk("DIVERGE linha perdida", m.avaliar(l3, t3, v3)[0] == "DIVERGE")
# digito trocado
l4, t4, v4 = m.parse_tabela(BASE.replace("R$ 121,61", "R$ 127,61"))
chk("DIVERGE digito", m.avaliar(l4, t4, v4)[0] == "DIVERGE")
chk("ILEGIVEL", m.avaliar(*m.parse_tabela("nada aqui"))[0] == "ILEGIVEL")
# certidao com valor diferente do TOTAL
l5, t5, v5 = m.parse_tabela(BASE.replace("ativa de R$ 3.786,16", "ativa de R$ 3.788,16"))
chk("DIVERGE certidao", m.avaliar(l5, t5, v5)[0] == "DIVERGE")

real = Path(r"G:\Meu Drive\PROFISSIONAL\OAB-PROCURADOR\MONITORAMENTO-TRIBUNAIS\AUTOS\0986234-76.2024.4.05.8201\20261130-180458\004_92441301_CDA-GRU.pdf")
if real.exists() and "--rapido" not in sys.argv:
    r = subprocess.run([sys.executable, "-I", str(AQUI / "ocr_autos.py"), "cda", str(real), "--principal-original", "208330"],
                       capture_output=True, text=True, encoding="utf-8")
    j = json.loads(r.stdout)
    chk("real CONFERE", j["estado"] == "CONFERE" and r.returncode == 0)
    chk("real cabecalho", j.get("cabecalho_confirmado") is True)
    chk("real ipca", j.get("ipca_total") == 45282)
    chk("real rateio", j.get("rateio", {}).get("correcao_original") == 37734)

print("FALHAS: " + ", ".join(falhas) if falhas else "OCR-AUTOS-OK")
sys.exit(1 if falhas else 0)
