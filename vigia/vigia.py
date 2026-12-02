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
import threading
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cronometro  # noqa: E402

VERSAO = "1.1.0"  # 02/12/2026: pre_autos (1.0.9); remessas + PJe por CPF na pre-leitura e conferencia de horarios
RAIZ = Path(__file__).resolve().parent
FILA = Path(r"G:\Meu Drive\PROFISSIONAL\OAB-PROCURADOR\SOLUCOES-AUTOMACOES\CENTRAL-ANALISE-FILA")
TRATADOS = FILA / "tratados"
PEDIDOS_LOCAL = Path(r"G:\.shortcut-targets-by-id\1q4n3NTnepeb2dIHSHzh8ygc9E9OAC-1w\ACORDOS 2026\_CENTRAL-ANALISE\pedidos")
DADOS = RAIZ / "data"
LOG = DADOS / "vigia.log"
ESTADO = DADOS / "estado.json"
MCP = Path.home() / ".central-analise" / "mcp.json"   # gerado por registrar_cli.py (tem chaves; fora do Drive)
CLAUDE = Path(os.environ.get("APPDATA", "")) / "npm" / "claude.cmd"
RE_AVISO = re.compile(r"^P-\d{8}-\d{3}\.txt$")

INTERVALO_S = 15
TEMPO_MAX_S = 50 * 60          # mata a rodada que passar disso
JANELA_TAREFA = range(0)    # 30/11/2026: a tarefa de cada hora so vigia a fila; nao analisa mais   # minutos :04-:12 das horas uteis = rodada da tarefa agendada; espera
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
    # 30/11/2026 (1.0.5): lista de execucoes da JFPB por script, sem IA (decisao do titular)
    "PowerShell(py -I C:\\dev\\central-analise-vigia\\localizar_execucao.py:*)", "Bash(py -I C:/dev/central-analise-vigia/localizar_execucao.py:*)",
    # 30/11/2026 (1.0.6): OCR local das paginas sem texto dos autos e leitura conferida da CDA (decisao do titular)
    "PowerShell(py -I C:\\dev\\central-analise-vigia\\ocr_autos.py:*)", "Bash(py -I C:/dev/central-analise-vigia/ocr_autos.py:*)",
    # 30/11/2026 (1.0.7): o modelo chama pelo Bash com barra invertida; sem estas formas os scripts eram negados (P-20261130-009)
    "Bash(py -I C:\\dev\\central-analise-vigia\\localizar_execucao.py:*)", "Bash(py -I C:\\\\dev\\\\central-analise-vigia\\\\localizar_execucao.py:*)",
    "Bash(py -I C:\\dev\\central-analise-vigia\\ocr_autos.py:*)", "Bash(py -I C:\\\\dev\\\\central-analise-vigia\\\\ocr_autos.py:*)",
    # caminho entre aspas simples ou duplas (forma medida no teste_permissoes.py)
    "Bash(py -I 'C:\\dev\\central-analise-vigia\\localizar_execucao.py':*)", "Bash(py -I \"C:\\dev\\central-analise-vigia\\localizar_execucao.py\":*)",
    "Bash(py -I 'C:\\dev\\central-analise-vigia\\ocr_autos.py':*)", "Bash(py -I \"C:\\dev\\central-analise-vigia\\ocr_autos.py\":*)",
    "Bash(py -I 'C:\\dev\\central-analise-vigia\\ocr_autos.py')", "Bash(py -I 'C:\\dev\\central-analise-vigia\\localizar_execucao.py')",
    # 01/12/2026 (1.0.8): barra normal entre aspas (forma usada pelo robo no P-20261201-008); o roteiro passa a usar C:/dev/...
    "Bash(py -I \"C:/dev/central-analise-vigia/localizar_execucao.py\":*)", "Bash(py -I C:/dev/central-analise-vigia/localizar_remessas.py:*)", "Bash(py -I \"C:/dev/central-analise-vigia/localizar_remessas.py\":*)", "PowerShell(py -I C:/dev/central-analise-vigia/localizar_remessas.py:*)", "Bash(py -I C:/dev/central-analise-vigia/jfpb_legado.py buscar:*)", "Bash(py -I \"C:/dev/central-analise-vigia/jfpb_legado.py\" buscar:*)", "Bash(py -I 'C:/dev/central-analise-vigia/localizar_execucao.py':*)",
    "Bash(py -I \"C:/dev/central-analise-vigia/ocr_autos.py\":*)", "Bash(py -I 'C:/dev/central-analise-vigia/ocr_autos.py':*)",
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


PRE_LEITURA = [r"C:\dev\edge-hub\.venv\Scripts\python.exe", str(RAIZ / "pre_leitura.py")]


def pre_leitura(pedido):
    """1.0.8 (01/12/2026, decisao do titular): o vigia le o Cadastro e a lista JFPB antes de chamar o robo."""
    t0 = time.time()
    try:
        p = subprocess.run([*PRE_LEITURA, pedido], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=300, creationflags=0x08000000)
        linha = (p.stdout or "").strip().splitlines()[-1:] or [""]
        r = json.loads(linha[0]) if linha[0].startswith("{") else {"estado": "FALHOU", "detalhe": (p.stderr or "")[-300:]}
    except Exception as ex:  # noqa: BLE001  nunca bloqueia o pedido
        r = {"estado": "FALHOU", "detalhe": f"{type(ex).__name__}: {ex}"}
    lj = r.get("lista_jfpb") or {}
    log(f"pre_leitura {pedido} {r.get('estado')} lista={lj.get('estado')} em {round(time.time() - t0, 1)} s")
    return r


PRE_AUTOS = [r"C:\dev\edge-hub\.venv\Scripts\python.exe", str(RAIZ / "pre_autos.py")]


def pre_autos(pedido, pre):
    """1.0.9 (02/12/2026, decisao do titular): baixa e extrai em SEGUNDO PLANO os autos das execucoes da lista JFPB
    (coincidencia exata), enquanto o robo le os outros sistemas. Nunca bloqueia nem derruba a rodada."""
    try:
        achados = ((pre or {}).get("lista_jfpb") or {}).get("achados") or []
        nums = []
        for a in achados:
            n = str(a.get("processo") or "").strip()
            if a.get("coincidencia") == "exato" and n and n not in nums:
                nums.append(n)
        for n in (((pre or {}).get("pje_cpf") or {}).get("execucoes_oab") or []):   # 1.1.0: achadas pelo CPF
            if n and n not in nums:
                nums.append(n)
        if not nums:
            return []
        subprocess.Popen([*PRE_AUTOS, pedido, *nums[:4]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         cwd=str(RAIZ), creationflags=0x08000000)
        log(f"pre_autos {pedido} iniciado em segundo plano: {', '.join(nums[:4])}")
        return nums[:4]
    except Exception as ex:  # noqa: BLE001
        log(f"pre_autos {pedido} nao iniciou: {type(ex).__name__}: {ex}")
        return []


TRAVA_LISTA = DADOS / "lista-jfpb.trava"   # 1.1.0: atualizar_lista_jfpb.py usa o PJe da ponte; a rodada espera


def esperar_lista(pedido):
    t0 = time.time()
    avisou = False
    while TRAVA_LISTA.exists() and time.time() - TRAVA_LISTA.stat().st_mtime < 40 * 60 and time.time() - t0 < 40 * 60:
        if not avisou:
            log(f"rodada {pedido} aguardando a atualizacao da lista JFPB terminar")
            avisou = True
        time.sleep(15)


def rodar(pedido):
    esperar_lista(pedido)
    s = sentinela()
    pre = pre_leitura(pedido)
    adiantados = pre_autos(pedido, pre)
    aviso_autos = ("" if not adiantados else
                   f"\nAUTOS ADIANTADOS PELO VIGIA (em segundo plano agora): {', '.join(adiantados)}. Leia PRIMEIRO "
                   "Cadastro, Protheus, Gerador e SIGA (em chamadas sem o PJe junto); so depois chame "
                   "hub_pje_autos_texto desses processos, uma chamada por vez: se o download ainda estiver em curso, "
                   "a chamada espera e devolve tudo do cache.\n")
    prompt = (RAIZ / "prompt.txt").read_text(encoding="utf-8") + f"\nPedido a tratar primeiro: {pedido}\n" + \
        f"\nSENTINELA DO CADASTRO (rodada pelo vigia agora): {json.dumps(s, ensure_ascii=False)}\n" + \
        f"\nPRE-LEITURA DO VIGIA (Cadastro, lista JFPB, remessas da OAB/PB e PJe pelo CPF, lidos agora por script): " \
        f"{json.dumps(pre, ensure_ascii=False)}\n" + \
        aviso_autos
    # 30/11/2026: stream-json carimbado na chegada = cronometro deterministico (cronometro.py); o modelo nao marca horario.
    cmd = [str(CLAUDE), "-p", "--model", "claude-sonnet-5-5", "--effort", "medium", "--mcp-config", str(MCP),
           "--allowedTools", *FERRAMENTAS, "--disallowedTools", *NEGADAS, "--output-format", "stream-json", "--verbose"]
    carimbo = agora().strftime('%Y%m%d-%H%M%S')
    saida = DADOS / "rodadas" / f"{pedido}-{carimbo}.txt"
    bruto = DADOS / "rodadas" / f"{pedido}-{carimbo}.jsonl"
    saida.parent.mkdir(parents=True, exist_ok=True)
    cron = cronometro.Cronometro()
    env = {k: v for k, v in os.environ.items()
           if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL")}
    codigo = None
    with bruto.open("w", encoding="utf-8") as fb:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                encoding="utf-8", errors="replace", cwd=str(RAIZ), creationflags=0x08000000, env=env)
        relogio = threading.Timer(TEMPO_MAX_S, proc.kill)
        relogio.start()
        try:
            proc.stdin.write(prompt)
            proc.stdin.close()
            for linha in proc.stdout:
                fb.write(f"{time.time():.3f}\t{linha}")
                try:
                    cron.linha(linha)
                except Exception as ex:  # noqa: BLE001  1.0.5: o cronometro nunca derruba a rodada
                    cron.ignorados += 1
                    log(f"cronometro ignorou evento {pedido}: {type(ex).__name__}: {ex}")
            codigo = proc.wait()
        finally:
            vencido = not relogio.is_alive() and codigo not in (0,)
            relogio.cancel()
            # 1.0.5: se o vigia sair deste bloco com a analise viva, encerra-a (sem rodada solta e sem colisao)
            if proc.poll() is None:
                proc.kill()
                log(f"rodada {pedido} encerrada pelo vigia (saida anormal do laco)")
                codigo = codigo if codigo is not None else "encerrada"
            if codigo is None:
                codigo = proc.returncode
        if vencido and codigo != 0:
            codigo = "timeout"
    saida.write_text(cron.resultado or "(sem resultado final)", encoding="utf-8")
    r = cron.resumo()
    (DADOS / "tempos").mkdir(exist_ok=True)
    (DADOS / "tempos" / f"{pedido}-{carimbo}.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"tempos {pedido} {cronometro.linha_log(r)}")
    if cron.ignorados:
        log(f"tempos {pedido} eventos_ignorados={cron.ignorados}")
    if not cron.escreveu_cruzamento:
        destino = "nao_anexado (esta rodada nao gravou o cruzamento)"
    else:
        try:
            destino = cronometro.anexar_ao_cruzamento(PEDIDOS_LOCAL, pedido, r)
        except Exception as ex:  # noqa: BLE001
            destino = f"erro {type(ex).__name__}: {ex}"
    log(f"tempos {pedido} cruzamento={destino}")
    fim = (cron.resultado or "").strip().splitlines()[-1:] or [""]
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
    try:
        codigo, fim, saida = rodar(pedido)
    except Exception as ex:  # noqa: BLE001  1.0.5: falha do vigia fecha o aviso; nunca relanca o pedido sozinho
        codigo, fim, saida = "erro_vigia", f"{type(ex).__name__}: {ex}", DADOS / "rodadas" / f"{pedido}-erro.txt"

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
