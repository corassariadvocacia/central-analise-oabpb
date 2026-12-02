"""teste_jfpb_legado.py (02/12/2026): indice do PJe legado da JFPB - normalizacao da linha e busca por nome.
Imprime JFPB-LEGADO-OK ou falha."""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, r"C:\dev\edge-hub")
import jfpb_legado as cli  # noqa: E402
from edge_hub import jfpb_legado as leg  # noqa: E402

linha = {"classe": "EXECUÇÃO DE TÍTULO EXTRAJUDICIAL", "numero_tela": "0972204-40.2019.4.05.8200S",
         "partes": [{"papel": "EXEQUENTE", "nome": "ORDEM DOS ADVOGADOS DO BRASIL SECAO DA PARAIBA"},
                    {"papel": "EXECUTADO", "nome": "WALDICE MENDONCA DA SILVA PORTO"}],
         "orgao": "3ª VARA FEDERAL", "assunto": "Anuidades OAB|", "ultimo_evento": "Baixa Definitiva"}
p = leg.normalizar(linha)
assert p["processo"] == "0972204-15.2019.4.05.8200" and p["numero_tela"].endswith("S")
assert leg.normalizar({"numero_tela": "sem numero"}) is None

with tempfile.TemporaryDirectory() as d:
    cli.INDICE = Path(d) / "JFPB-LEGADO-OAB.json"
    assert cli.buscar("WALDICE MENDONCA DA SILVA PORTO")["estado"] == "INDICE_AUSENTE"
    cli.INDICE.write_text(json.dumps({"colhido_em": "2026-12-02", "completo": True, "lidos": 1, "processos": [p]}), encoding="utf-8")
    r = cli.buscar("Waldice Mendonça da Silva Porto")
    assert r["estado"] == "ACHOU" and r["achados"][0]["coincidencia"] == "exato" and r["achados"][0]["papel_oab"] == "EXEQUENTE", r
    assert cli.buscar("ORDEM DOS ADVOGADOS DO BRASIL")["estado"] == "NADA_NO_LEGADO"   # a propria OAB nao conta
    assert cli.buscar("FULANO DE TAL")["estado"] == "NADA_NO_LEGADO"
    assert cli.buscar("WALDICE")["estado"] == "NOME_INSUFICIENTE"
print("JFPB-LEGADO-OK")
