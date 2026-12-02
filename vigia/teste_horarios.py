"""teste_horarios.py (02/12/2026): o vigia confere os horarios que o robo grava na planilha.
1) caso sintetico: horario certo passa, horario 5 min a frente diverge, criado_em antigo e ignorado;
2) replay de uma rodada real (jsonl carimbado) com o relogio do carimbo. Imprime HORARIOS-OK ou falha."""
import glob
import json
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cronometro  # noqa: E402


def ev_sheets(iso_list):
    return json.dumps({"type": "assistant", "message": {"content": [{
        "type": "tool_use", "id": "x", "name": "mcp__Google_Sheets__update_values",
        "input": {"range": "Pedidos!H5:J5", "values": [iso_list]}}]}})


def sintetico():
    base = datetime(2026, 12, 2, 11, 35, 0).astimezone()
    relogio = [base.timestamp() - 300]
    orig = time.time
    time.time = lambda: relogio[0]
    try:
        c = cronometro.Cronometro()          # partida 11:30
        relogio[0] = base.timestamp()        # chamada as 11:35
        c.linha(ev_sheets(["2026-12-02T11:35:20-03:00", "2026-12-02T11:40:00-03:00", "2026-12-01T09:00:00-03:00"]))
    finally:
        time.time = orig
    r = c.resumo()["horarios"]
    assert r["conferidos"] == 2, r
    assert len(r["divergentes"]) == 1 and r["divergentes"][0]["gravado"].startswith("2026-12-02T11:40"), r
    md = cronometro.markdown({**c.resumo(), "etapas": []})
    assert "não batem" in md, md
    return r


def replay(arq):
    linhas = Path(arq).read_text(encoding="utf-8").splitlines()
    ts = [float(l.split("\t", 1)[0]) for l in linhas if "\t" in l]
    relogio = [ts[0]]
    orig = time.time
    time.time = lambda: relogio[0]
    try:
        c = cronometro.Cronometro()
        for l in linhas:
            if "\t" not in l:
                continue
            t, j = l.split("\t", 1)
            relogio[0] = float(t)
            c.linha(j)
    finally:
        time.time = orig
    return c.resumo()["horarios"]


if __name__ == "__main__":
    print("sintetico:", sintetico())
    for arq in sys.argv[1:] or sorted(glob.glob(str(Path(__file__).parent / "data/rodadas/P-20261202-004-*.jsonl"))):
        print(Path(arq).name, json.dumps(replay(arq), ensure_ascii=False))
    print("HORARIOS-OK")
