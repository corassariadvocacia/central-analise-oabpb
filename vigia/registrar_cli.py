"""Gera ~/.central-analise/mcp.json para o Claude Code do vigia, copiando do Claude Desktop
os servidores ponte-oab, deepseek-dev e decisor-jev (com as chaves que ja estao la, sem imprimi-las),
e cria o atalho de inicio automatico do vigia na pasta Inicializar do Windows.
Uso: python registrar_cli.py [--sem-atalho]
"""
import json, os, sys
from pathlib import Path

CFG = Path(os.environ["LOCALAPPDATA"]) / "Claude-Data" / "claude_pzs8sxrjxfjjc" / "claude_desktop_config.json"
DEST = Path.home() / ".central-analise" / "mcp.json"
NOMES = ["ponte-oab", "deepseek-dev", "decisor-jev"]
RAIZ = Path(__file__).resolve().parent

dados = json.loads(CFG.read_text(encoding="utf-8"))
srv = dados.get("mcpServers", {})
faltam = [n for n in NOMES if n not in srv]
if faltam:
    print("FALTAM no Claude Desktop:", faltam); sys.exit(1)
DEST.parent.mkdir(parents=True, exist_ok=True)
DEST.write_text(json.dumps({"mcpServers": {n: srv[n] for n in NOMES}}, ensure_ascii=False, indent=1), encoding="utf-8")
print("MCP-OK", DEST, NOMES)
if "--sem-atalho" not in sys.argv:
    pyw = Path(sys.executable).with_name("pythonw.exe")
    ini = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "Central Analise Vigia.cmd"
    ini.write_text(f'@echo off\r\nstart "" "{pyw}" "{RAIZ / "vigia.py"}"\r\n', encoding="ascii")
    print("ATALHO-OK", ini)
