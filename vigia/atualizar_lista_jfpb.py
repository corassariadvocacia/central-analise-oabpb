"""atualizar_lista_jfpb.py 1.0.0 (02/12/2026, decisao do titular): atualizacao SEMANAL da lista de execucoes de
anuidades da JFPB, so com os processos novos.
1) acervo do Painel do Procurador no PJe 1G do TRF5 pela ponte-oab (somente leitura: nao abre processo, expediente
   nem Peticionar);  2) MNI (consultarProcesso, sem ciencia) SO dos numeros que ainda nao estao em mni-acervo.jsonl;
3) classificar.py + gerar_saidas.py -> EXECUCOES-ANUIDADES-JFPB-<data>.xlsx (o localizar_execucao.py usa a mais nova).
Autocontencao: so publica a lista nova se o acervo lido cobrir >= 97% do esperado e nao encolher; senao mantem a
anterior e registra. Ledger em data\\ledger\\lista-jfpb.jsonl. Uso: python atualizar_lista_jfpb.py [--sem-acervo]"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
D = Path(r"G:\Meu Drive\PROFISSIONAL\OAB-PROCURADOR\MONITORAMENTO-TRIBUNAIS\edge-ponte")
LEDGER = RAIZ / "data" / "ledger" / "lista-jfpb.jsonl"
PAINEL = "https://pje1g.trf5.jus.br/pje/Painel/painel_usuario/advogado.seam"
REC = "pje-trf5-1g"
COBERTURA_MIN = 0.97

JS_JURS = r"""
const tab = document.querySelector('#tabAcervo_lbl'); if (!tab) return null; tab.click();
await new Promise(r => setTimeout(r, 7000));
return [...new Set([...document.querySelectorAll('#formAbaAcervo a, [id*=Acervo] a')]
  .map(a => a.textContent.replace(/\s+/g, ' ').trim()).filter(t => /^[A-Z]{2} \/ .+ \d+$/.test(t)))];
"""
JS_ABRIR_JUR = r"""
const alvo = %s;
const a = [...document.querySelectorAll('#formAbaAcervo a, [id*=Acervo] a')]
  .find(x => x.textContent.replace(/\s+/g, ' ').trim().startsWith(alvo + ' '));
if (!a) return false; a.click(); await new Promise(r => setTimeout(r, 6000)); return true;
"""
JS_ROWS = r"""
return [...document.querySelectorAll("tr[class*='rich-table-row']")].filter(tr => tr.querySelector('a.numero-processo-acervo')).map(tr => {
  const t = tr.querySelector('a.numero-processo-acervo').textContent.trim();
  const info = [...tr.querySelectorAll('.informacoes-linha-acervo > div')].map(d => d.textContent.trim());
  return {rotulo: t, info};
});
"""
JS_PROX = r"""
const pag = %d;
const tds = [...document.querySelectorAll("[id='formAcervo:tbProcessos:scPendentes'] td")];
let td = tds.find(x => x.textContent.trim() === String(pag + 1)) || tds.find(x => (x.getAttribute('onclick') || '').includes("'next'"));
if (!td) return false; td.click(); await new Promise(r => setTimeout(r, 3500)); return true;
"""


def log(evento, **kw):
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    linha = {"quando": datetime.now().astimezone().isoformat(timespec="seconds"), "evento": evento, **kw}
    with LEDGER.open("a", encoding="utf-8") as f:
        f.write(json.dumps(linha, ensure_ascii=False) + "\n")
    print(json.dumps(linha, ensure_ascii=False), flush=True)


def parse(r, jur):
    m = re.match(r"(.*?)\s+(\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4})", r["rotulo"])
    info = r["info"]
    d = {"jurisdicao": jur, "classe_sigla": m.group(1) if m else "", "numero": m.group(2) if m else r["rotulo"],
         "partes": info[0] if info else "", "orgao": "", "distribuido": "", "ultimo_mov": ""}
    for x in info[1:]:
        if x.startswith("Distribu"):
            d["distribuido"] = x.split("em", 1)[-1].strip()
        elif "ltimo movimento" in x or x.lower().startswith("último"):
            d["ultimo_mov"] = x.split(":", 1)[-1].strip()
        elif not d["orgao"]:
            d["orgao"] = x.lstrip("/").strip()
    return d


def ambiente():
    cfg = json.loads((Path.home() / ".central-analise" / "mcp.json").read_text(encoding="utf-8"))["mcpServers"]["ponte-oab"]
    for k, v in (cfg.get("env") or {}).items():
        os.environ.setdefault(k, v)
    sys.path.insert(0, r"C:\dev\edge-hub")


def js(hub, corpo):
    r = hub.js(corpo, receita=REC)
    if r.get("estado") != "OK":
        raise RuntimeError(f"js: {r}")
    return r.get("resultado")


def extrair_acervo():
    from edge_hub.servico import Hub
    hub = Hub()
    try:
        hub.abrir()   # de madrugada o Edge da ponte pode estar fechado
    except Exception as e:  # noqa: BLE001
        log("abrir_ponte", aviso=f"{type(e).__name__}: {e}"[:200])
    lg = hub.login(REC)
    if lg.get("estado") not in ("OK", "SESSAO_OK", "LOGADO"):
        raise RuntimeError(f"login PJe: {lg.get('estado')}")
    r = hub.navegar(PAINEL, receita=REC)
    if r.get("estado") != "OK":
        raise RuntimeError(f"painel: {r}")
    time.sleep(4)
    jurs = js(hub, JS_JURS)
    if not jurs:
        raise RuntimeError("aba Acervo ou jurisdicoes nao encontradas")
    res = {"gerado_em": datetime.now().astimezone().isoformat(timespec="seconds"), "jurisdicoes": {}}
    for j in jurs:
        nome = re.sub(r"\s+\d+$", "", j)
        esperado = int(j.split()[-1])
        if not js(hub, JS_ABRIR_JUR % json.dumps(nome)):
            log("jurisdicao_nao_abriu", jurisdicao=nome)
            continue
        vistos, pagina, parado = {}, 1, 0
        while True:
            novos = 0
            for row in js(hub, JS_ROWS) or []:
                d = parse(row, nome)
                if d["numero"] not in vistos:
                    vistos[d["numero"]] = d
                    novos += 1
            if len(vistos) >= esperado:
                break
            parado = parado + 1 if novos == 0 else 0
            if parado >= 3 or pagina > 200 or not js(hub, JS_PROX % pagina):
                break
            pagina += 1
        res["jurisdicoes"][nome] = {"esperado": esperado, "processos": list(vistos.values())}
        log("jurisdicao", jurisdicao=nome, lidos=len(vistos), esperado=esperado, paginas=pagina)
    return res


def mni_novos(numeros):
    from edge_hub.pje_mni import mni, servico
    orig = mni.interpretar

    def interp(r, *a, **kw):   # acrescenta o valor da causa (mesmo campo da lista de 14/10)
        out = orig(r, *a, **kw)
        try:
            if out.get("estado") == "OK":
                txt = r.corpo.decode("utf-8", "replace")
                i = txt.find("valorCausa")
                if i >= 0:
                    j = txt.find(">", i); k = txt.find("<", j)
                    out["valor_causa"] = txt[j + 1:k].strip()
        except Exception as e:  # noqa: BLE001
            out["valor_causa_erro"] = str(e)[:100]
        return out
    mni.interpretar = interp
    saida = D / "mni-acervo.jsonl"
    feitos = set()
    if saida.exists():
        for l in saida.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(l)
            except ValueError:
                continue
            if r.get("estado") == "OK":
                feitos.add(r["processo"])
    pend = [n for n in numeros if n not in feitos]
    log("mni_inicio", novos=len(pend), ja_feitos=len(feitos))
    p = servico.Ponte()
    falhas = 0
    with saida.open("a", encoding="utf-8") as f:
        for n in pend:
            try:
                r = p.processo_consultar(n, movimentos=True)
            except Exception as e:  # noqa: BLE001
                r = {"estado": "ERRO", "processo": n, "erro": f"{type(e).__name__}: {e}"}
            if r.get("estado") != "OK":
                falhas += 1
                if falhas >= 10:
                    log("mni_disjuntor", falhas=falhas)
                    break
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    log("mni_fim", consultados=len(pend), falhas=falhas)
    return len(pend), falhas


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ambiente()
    hoje = datetime.now().strftime("%Y-%m-%d")
    arq = D / "acervo-jfpb.json"
    anterior = json.loads(arq.read_text(encoding="utf-8"))
    tot_ant = sum(len(v["processos"]) for v in anterior["jurisdicoes"].values())
    if "--sem-acervo" in sys.argv:
        novo = anterior
    else:
        novo = extrair_acervo()
        tot = sum(len(v["processos"]) for v in novo["jurisdicoes"].values())
        esp = sum(v["esperado"] for v in novo["jurisdicoes"].values())
        if not esp or tot / esp < COBERTURA_MIN or tot < tot_ant:
            log("acervo_rejeitado", lidos=tot, esperado=esp, anterior=tot_ant, motivo="cobertura baixa ou encolheu")
            return 2
        shutil.copy2(arq, D / f"acervo-jfpb.bak-{hoje}.json")
        arq.write_text(json.dumps(novo, ensure_ascii=False, indent=1), encoding="utf-8")
        log("acervo_ok", lidos=tot, esperado=esp, anterior=tot_ant)
    numeros = [p["numero"] for v in novo["jurisdicoes"].values() for p in v["processos"]]
    n, falhas = mni_novos(numeros)
    for script in ("classificar.py",):
        r = subprocess.run(["py", "-I", str(D / script)], capture_output=True, text=True, encoding="utf-8", errors="replace")
        log("etapa", script=script, codigo=r.returncode, saida=(r.stdout or r.stderr)[-300:])
        if r.returncode:
            return 3
    # gerar_saidas.py tem a data da 1a lista fixa no nome do arquivo: roda uma copia com a data de hoje
    fonte = (D / "gerar_saidas.py").read_text(encoding="utf-8").replace("EXECUCOES-ANUIDADES-JFPB-2026-10-14.xlsx",
                                                                       f"EXECUCOES-ANUIDADES-JFPB-{hoje}.xlsx")
    tmp = RAIZ / "data" / "_gerar_saidas_hoje.py"
    tmp.write_text(fonte, encoding="utf-8")
    r = subprocess.run(["py", "-I", str(tmp)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    log("etapa", script="gerar_saidas.py", codigo=r.returncode, saida=(r.stdout or r.stderr)[-300:])
    if r.returncode:
        return 4
    log("lista_publicada", arquivo=f"EXECUCOES-ANUIDADES-JFPB-{hoje}.xlsx", mni_novos=n, mni_falhas=falhas)
    return 0


TRAVA = RAIZ / "data" / "lista-jfpb.trava"


def rodada_em_curso() -> bool:
    """Ha analise da Central usando a ponte agora (claude com stream-json ou pre-leitura/pre-autos do vigia)?"""
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and $_.CommandLine -match "
                        "'stream-json|pre_leitura\\.py|pre_autos\\.py' } | Measure-Object | ForEach-Object Count"],
                       capture_output=True, text=True, creationflags=0x08000000)
    try:
        return int((r.stdout or "0").strip() or 0) > 0
    except ValueError:
        return True


if __name__ == "__main__":
    codigo = 1
    try:
        # 02/12/2026: a 1a execucao colidiu com a pre-leitura (busca por CPF navegou a mesma aba do PJe). Agora: espera a
        # rodada em curso acabar (ate 30 min) e trava o vigia (lista-jfpb.trava) enquanto le o acervo.
        t0 = time.time()
        while rodada_em_curso() and time.time() - t0 < 30 * 60:
            time.sleep(20)
        if rodada_em_curso():
            log("adiado", motivo="analise da Central em curso ha 30 min")
        else:
            TRAVA.write_text(f"{os.getpid()} {datetime.now().isoformat(timespec='seconds')}", encoding="utf-8")
            try:
                codigo = main()
            finally:
                TRAVA.unlink(missing_ok=True)
    except Exception as e:  # noqa: BLE001  roda sem console (tarefa semanal): a falha vai ao ledger
        log("falhou", erro=f"{type(e).__name__}: {e}"[:400])
        codigo = 1
    sys.exit(codigo)
