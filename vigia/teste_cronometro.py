"""Teste do cronômetro com uma rodada simulada no formato stream-json."""
import json, sys, time, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import cronometro as c

def ev_uso(i, nome, entrada):
    return json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": i, "name": nome, "input": entrada}]}})
def ev_res(i):
    return json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": i, "content": "ok"}]}})

cr = c.Cronometro()
seq = [("a", "mcp__ponte-oab__hub_status", {}),
       ("b", "mcp__ponte-oab__hub_ler_cadastro", {"inscricao": "14339"}),
       ("c", "mcp__ponte-oab__hub_ler_protheus", {"inscricao": "14339"}),
       ("d", "mcp__claude_ai_Google_Sheets__get_values", {"spreadsheetId": "1xiktyzuA2CsKuPExFOa8pNioaz0yF9VplWd9nAIqiPk"}),
       ("e", "mcp__ponte-oab__hub_pje_autos_texto", {"numero": "x"}),
       ("f", "PowerShell", {"command": 'node "G:\\Meu Drive\\x\\motor-acordos\\scripts\\proposta.mjs" caso.json'}),
       ("g", "mcp__claude_ai_Google_Drive__create_file", {"title": "minuta.txt"}),
       ("h", "mcp__claude_ai_Google_Sheets__update_values", {"spreadsheetId": "1Kz398"})]
for i, n, e in seq:
    cr.linha(ev_uso(i, n, e)); time.sleep(0.05); cr.linha(ev_res(i))
cr.linha(json.dumps({"type": "result", "result": "Resultado: PRONTO 1"}))
r = cr.resumo()
por = {l["etapa"]: l for l in r["etapas"]}
assert por["pre_voo"]["chamadas"] == 1 and por["cadastro"]["chamadas"] == 1 and por["protheus"]["chamadas"] == 1
assert por["gerador"]["chamadas"] == 1 and por["pje"]["chamadas"] == 1 and por["motor"]["chamadas"] == 1
assert por["drive"]["chamadas"] == 2 and por["siga"]["chamadas"] == 0
assert cr.resultado == "Resultado: PRONTO 1"
d = Path(tempfile.mkdtemp()); (d / "P-1 insc 1").mkdir(); (d / "P-1 insc 1" / "cruzamento.md").write_text("# x\n", encoding="utf-8")
assert c.anexar_ao_cruzamento(d, "P-1", r, espera_s=1) == "anexado"
assert c.anexar_ao_cruzamento(d, "P-1", r, espera_s=1) == "ja_tinha"
assert "Sem chamada nesta rodada" in (d / "P-1 insc 1" / "cruzamento.md").read_text(encoding="utf-8")
print("CRONOMETRO-OK", c.linha_log(r))
