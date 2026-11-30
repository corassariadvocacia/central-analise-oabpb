"""Vigia da Central de Analise (PC ThiagoCorassari) - 1.0.0, 28/11/2026.

Olha a pasta CENTRAL-ANALISE-FILA (Drive sincronizado em G:). O despachante (Apps Script do titular)
grava ali <id>.txt quando chega pedido RECEBIDO. O vigia inicia o Claude Code (Sonnet, esforco medio)
com o roteiro da Central e move o aviso para a subpasta "tratados". Nunca apaga arquivo.

Uso: pythonw vigia.py            (laco continuo; uma instancia so)
     python  vigia.py --uma-vez  (trata no maximo um aviso e sai; para teste)
     python  vigia.py --status
"""
import datetime as dt
import json
import msvcrt
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

VERSAO = "1.0.4"
RAIZ = Path(__file__).resolve().parent
FILA = Path(r"G:\Meu Drive\PROFISSIONAL\OAB-PROCURADOR\SOLUCOES-AUTOMACOES\CENTRAL-ANALISE-FILA")
TRATADOS = FILA / "tratados"
DADOS = RAIZ / "data"
LOG = DADOS / "vigia.log"
ESTADO = DADOS / "estado.json"
MCP = Path.home() / ".central-analise" / "mcp.json"   # gerado por registrar_cli.py (tem chaves; fora do Drive)
CLAUDE = Path(os.environ.get("APPDATA", "")) / "npm" / "claude.cmd"
RE_AVISO = re.compile(r"^P-\d{8}-\d{3}\.txt$")

INTERVALO_S = 15
TEMPO_MAX_S = 50 * 60          # mata a rodada que passar disso
JANELA_TAREFA = range(4, 13)   # minutos :04-:12 das horas uteis = rodada da tarefa agendada; espera
TETO_HORA = 6                  # rodadas por hora
FALHAS_PARA_PAUSA = 3
PAUSA_S = 30 * 60
FERRAMENTAS = [
    "mcp__ponte-oab", "mcp__deepseek-dev", "mcp__decisor-jev",
    "mcp__claude_ai_Google_Sheets", "mcp__claude_ai_Google_Drive",
    "Read", "Glob", "Grep", "Write",
    "Bash(node:*)", "Bash(date:*)", "PowerShell(Get-Date:*)",
    # 30/11/2026: o Claude Code 2.1 usa a ferramenta PowerShell no Windows; o motor (node) pedia aprovacao e parava o pedido.
    "PowerShell(node:*)", "PowerShell(Get-Content:*)", "PowerShell(Test-Path:*)",
]
NEGADAS = ["mcp__ponte-corassari", "Edit", "Bash(rm:*)", "Bash(del:*)", "Bash(rmdir:*)", "WebFetch", "WebSearch"]


def agora():
    return dt.datetime.now().astimezone()


def log(msg):
    DADOS.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(f"{agora().isoformat(timespec='seconds')} {msg}\n")


def ler_estado():
    try:
        return json.loads(ESTADO.read_text(encoding="utf-8"))
    except Exception:
        return {"rodadas": [], "falhas": 0, "pausa_ate": 0}


def gravar_estado(e):
    DADOS.mkdir(parents=True, exist_ok=True)
    tmp = ESTADO.with_suffix(".tmp")
    tmp.write_text(json.dumps(e, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, ESTADO)


def avisos():
    if not FILA.is_dir():
        return []
    return sorted(p for p in FILA.iterdir() if p.is_file() and RE_AVISO.match(p.name))


def mover_tratado(p, sufixo):
    TRATADOS.mkdir(exist_ok=True)
    destino = TRATADOS / f"{p.stem}-{agora().strftime('%Y%m%d-%H%M%S')}-{sufixo}.txt"
    shutil.move(str(p), str(destino))


def pode_rodar(e, t):
    if time.time() < e.get("pausa_ate", 0):
        return "pausa"
    if t.weekday() < 5 and 8 <= t.hour <= 18 and t.minute in JANELA_TAREFA:
        return "janela_tarefa"
    recentes = [r for r in e["rodadas"] if time.time() - r < 3600]
    if len(recentes) >= TETO_HORA:
        return "teto_hora"
    return None


SENTINELA = [r"C:\dev\edge-hub\.venv\Scripts\python.exe", r"C:\dev\edge-hub\sentinela_cadastro.py"]


def sentinela():
    """Teste-sentinela do leitor do Cadastro antes de cada pedido (titular, 28/11/2026). Nunca bloqueia o pedido."""
    t0 = time.time()
    try:
        p = subprocess.run(SENTINELA, capture_output=True, text=True, encoding="utf-8", timeout=120, creationflags=0x08000000)
        linha = (p.stdout or "").strip().splitlines()[-1:] or [""]
        r = json.loads(linha[0]) if linha[0].startswith("{") else {"estado": "SENTINELA_FALHOU", "detalhe": (p.stderr or "")[-300:]}
    except Exception as ex:  # noqa: BLE001
        r = {"estado": "SENTINELA_FALHOU", "detalhe": f"{type(ex).__name__}: {ex}"}
    log(f"sentinela {r.get('estado')} em {round(time.time() - t0, 1)} s")
    return r


def rodar(pedido):
    s = sentinela()
    prompt = (RAIZ / "prompt.txt").read_text(encoding="utf-8") + f"\nPedido a tratar primeiro: {pedido}\n" + \
        f"\nSENTINELA DO CADASTRO (rodada pelo vigia agora): {json.dumps(s, ensure_ascii=False)}\n"
    cmd = [str(CLAUDE), "-p", "--model", "claude-sonnet-5-5", "--effort", "medium", "--mcp-config", str(MCP),
           "--allowedTools", *FERRAMENTAS, "--disallowedTools", *NEGADAS, "--output-format", "text"]
    saida = DADOS / "rodadas" / f"{pedido}-{agora().strftime('%Y%m%d-%H%M%S')}.txt"
    saida.parent.mkdir(parents=True, exist_ok=True)
    with saida.open("w", encoding="utf-8") as f:
        try:
            # 1.0.4 (28/11/2026): chave de API no ambiente do Windows faz o Claude Code ignorar o login do claude.ai e
            # DESLIGA os conectores Google (Sheets/Drive). O vigia roda sempre com o login da conta, sem essas variaveis.
            env = {k: v for k, v in os.environ.items()
                   if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL")}
            p = subprocess.run(cmd, input=prompt, stdout=f, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                               cwd=str(RAIZ), timeout=TEMPO_MAX_S, creationflags=0x08000000, env=env)
            codigo = p.returncode
        except subprocess.TimeoutExpired:
            codigo = "timeout"
    fim = saida.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-1:] or [""]
    return codigo, fim[0][:200], saida


def ciclo(e):
    lista = avisos()
    if not lista:
        return "vazio"
    motivo = pode_rodar(e, agora())
    if motivo:
        return motivo
    aviso = lista[0]
    pedido = aviso.stem
    # avisos repetidos do mesmo pedido viram um so
    for outro in lista[1:]:
        if outro.stem == pedido:
            mover_tratado(outro, "duplicado")
    e["rodadas"] = [r for r in e["rodadas"] if time.time() - r < 3600] + [time.time()]
    gravar_estado(e)
    try:
        espera = int(time.time() - aviso.stat().st_mtime)
    except OSError:
        espera = -1
    log(f"inicio {pedido} espera_desde_aviso={espera}s")
    t0 = time.time()
    codigo, fim, saida = rodar(pedido)
    ok = codigo == 0 and "SEM_CONECTOR_GOOGLE" not in fim
    mover_tratado(aviso, "ok" if ok else "falha")
    log(f"fim {pedido} codigo={codigo} duracao={int(time.time() - t0)}s ultima_linha={fim!r} saida={saida.name}")
    if ok:
        e["falhas"] = 0
    else:
        e["falhas"] = e.get("falhas", 0) + 1
        if e["falhas"] >= FALHAS_PARA_PAUSA:
            e["pausa_ate"] = time.time() + PAUSA_S
            e["falhas"] = 0
            log(f"pausa de {PAUSA_S // 60} min apos {FALHAS_PARA_PAUSA} falhas seguidas")
    gravar_estado(e)
    return "rodou"


def main():
    if "--status" in sys.argv:
        print(json.dumps({"versao": VERSAO, "fila": str(FILA), "fila_existe": FILA.is_dir(), "avisos": [p.name for p in avisos()],
                          "claude": CLAUDE.exists(), "mcp": MCP.exists(), "estado": ler_estado()}, ensure_ascii=False, indent=1))
        return 0
    DADOS.mkdir(parents=True, exist_ok=True)
    trava = open(DADOS / "vigia.lock", "w")
    try:
        msvcrt.locking(trava.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        print("outra instancia do vigia ja esta rodando")
        return 1
    log(f"vigia {VERSAO} iniciado")
    if "--uma-vez" in sys.argv:
        r = ciclo(ler_estado())
        print(r)
        return 0
    while True:
        try:
            ciclo(ler_estado())
        except Exception as ex:   # nunca derruba o laco
            log(f"erro {type(ex).__name__}: {ex}")
        time.sleep(INTERVALO_S)


if __name__ == "__main__":
    sys.exit(main())
