"""Regressao do incidente de 30/11/2026 12h01 (P-20261130-003): o cronometro nao pode cair com eventos
fora do formato e so marca o cruzamento quando a propria rodada o grava. Usa os registros brutos locais
(data/rodadas; dados reais, fora do Drive e do GitHub); sem eles, sai com REGRESSAO-SEM-DADOS."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import cronometro
R = Path(__file__).resolve().parent / "data" / "rodadas"
casos = {"P-20261130-003-20261130-115517.jsonl": None, "P-20261130-003-20261130-120143.jsonl": False}
vistos = 0
for nome, espera_cruz in casos.items():
    arq = R / nome
    if not arq.exists():
        continue
    c = cronometro.Cronometro()
    for l in arq.read_text(encoding="utf-8", errors="replace").splitlines():
        c.linha(l.split("\t", 1)[-1])
    c.linha('{"type":"tool_progress","message":"texto livre"}')
    c.linha('"so uma string"')
    c.linha('[1,2]')
    assert c.ignorados >= 3, (nome, c.ignorados)
    if espera_cruz is not None:
        assert c.escreveu_cruzamento is espera_cruz, (nome, c.escreveu_cruzamento)
    vistos += 1
print("REGRESSAO-OK" if vistos else "REGRESSAO-SEM-DADOS", vistos)
