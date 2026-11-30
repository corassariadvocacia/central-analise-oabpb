"""Confere, com o Claude Code real e a lista de ferramentas do vigia, que os scripts locais NAO sao negados.
Uso: py -I teste_permissoes.py  -> imprime PERMISSOES-OK ou PERMISSOES-FALHOU."""
import json, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import vigia  # noqa: E402

PEDIDO = ("Use a ferramenta Bash (nao a PowerShell) e rode exatamente, com barras invertidas: "
          "py -I C:\\dev\\central-analise-vigia\\localizar_execucao.py \"ABELARDO JOSE DA SILVA JUNIOR\" ; "
          "depois, tambem pelo Bash: py -I C:\\dev\\central-analise-vigia\\ocr_autos.py . "
          "Responda so com as palavras ESTADO=<estado do primeiro JSON> e USO=<sim se o segundo imprimiu 'Uso:'>.")
cmd = [str(vigia.CLAUDE), "-p", PEDIDO, "--allowedTools", *vigia.FERRAMENTAS, "--disallowedTools", *vigia.NEGADAS,
       "--output-format", "json", "--model", "haiku"]
r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=170, cwd=str(vigia.RAIZ))
try:
    j = json.loads(r.stdout)
except Exception:
    print("PERMISSOES-FALHOU saida invalida", r.stdout[:400], r.stderr[:400]); sys.exit(1)
txt = j.get("result", "")
neg = j.get("permission_denials") or []
# comando encadeado (; && |) continua negado de proposito; so conta como falha a negativa de chamada simples
neg = [n for n in neg if not any(s in n.get("tool_input", {}).get("command", "") for s in (";", "&&", "|"))]
ok = not neg and "ESTADO=ACHOU" in txt and "USO=sim" in txt.replace("SIM", "sim")
print(("PERMISSOES-OK " if ok else "PERMISSOES-FALHOU ") + json.dumps({"resposta": txt[:200], "negadas": neg}, ensure_ascii=False)[:800])
sys.exit(0 if ok else 1)
