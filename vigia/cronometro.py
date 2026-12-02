"""Cronômetro determinístico da Central (30/11/2026).

O vigia roda o Claude Code com --output-format stream-json e carimba cada linha na hora em que chega.
Daqui saem os tempos de cada etapa pelas chamadas reais de ferramenta — o modelo não precisa anotar nada.
Etapas: pre_voo, cadastro, siga, protheus, gerador, pje, motor, drive (arquivos e planilha), outros; mais "modelo"
(tempo pensando/redigindo = total - soma das chamadas).
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime
from pathlib import Path

RE_ISO = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?[+-]\d{2}:\d{2}")
TOLERANCIA_S = 120
BASE_GERADOR = "1xiktyzuA2CsKuPExFOa8pNioaz0yF9VplWd9nAIqiPk".lower()
ORDEM = ["pre_voo", "cadastro", "siga", "protheus", "gerador", "pje", "motor", "drive", "outros"]


def etapa(nome: str, entrada) -> str:
    n = (nome or "").lower()
    s = json.dumps(entrada, ensure_ascii=False).lower() if entrada is not None else ""
    if "hub_ler_cadastro" in n or ("ponte-oab" in n and "portal-advocacia" in s):
        return "cadastro"
    if "hub_ler_protheus" in n or ("ponte-oab" in n and "protheus" in s):
        return "protheus"
    if "ponte-oab" in n and "siga" in s:
        return "siga"
    if "hub_pje" in n or ("ponte-oab" in n and "pje" in s):
        return "pje"
    if "ponte-oab" in n and any(k in n for k in ("hub_status", "hub_sistemas", "hub_sessao", "hub_login", "hub_abas")):
        return "pre_voo"
    if n in ("bash", "powershell") and "node" in s and any(k in s for k in ("proposta.mjs", "opcoes.mjs", "verificar.mjs")):
        return "motor"
    if "google_sheets" in n and BASE_GERADOR in s:
        return "gerador"
    if "google_drive" in n and any(k in n for k in ("search", "read", "download", "get_file")) and "gerador" in s:
        return "gerador"
    if "google_drive" in n or ("google_sheets" in n and any(k in n for k in ("update", "append", "batch"))):
        return "drive"
    return "outros"


class Cronometro:
    def __init__(self) -> None:
        self.t0 = time.time()
        self.abertas: dict[str, tuple[float, str]] = {}
        self.etapas: dict[str, dict] = {}
        self.resultado = ""
        self.escreveu_cruzamento = False   # 1.0.5: tempos so vao para o cruzamento que ESTA rodada gravou
        self.ignorados = 0                 # 1.0.5: eventos fora do formato (ex.: tool_progress com message texto)
        self.horarios_conferidos = 0       # 1.1.0: horarios gravados na planilha conferidos com o carimbo real
        self.horarios_divergentes: list[dict] = []

    def linha(self, texto: str) -> None:
        agora = time.time()
        try:
            ev = json.loads(texto)
        except (json.JSONDecodeError, TypeError):
            return
        if not isinstance(ev, dict):
            self.ignorados += 1
            return
        if ev.get("type") == "result":
            self.resultado = str(ev.get("result") or "")
            return
        msg = ev.get("message")
        # 30/11/2026 12h01: evento tool_progress trouxe "message" em texto e derrubou o vigia (AttributeError)
        if not isinstance(msg, dict) or not isinstance(msg.get("content"), list):
            if msg is not None:
                self.ignorados += 1
            return
        for item in msg["content"]:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "tool_use":
                et = etapa(item.get("name", ""), item.get("input"))
                self._conferir_horarios(item, agora)
                self.abertas[item.get("id")] = (agora, et)
                if et == "drive" and "cruzamento.md" in json.dumps(item.get("input"), ensure_ascii=False):
                    self.escreveu_cruzamento = True
            elif item.get("type") == "tool_result" and item.get("tool_use_id") in self.abertas:
                ini, et = self.abertas.pop(item["tool_use_id"])
                d = self.etapas.setdefault(et, {"inicio": ini, "fim": agora, "segundos": 0.0, "chamadas": 0})
                d["inicio"] = min(d["inicio"], ini)
                d["fim"] = max(d["fim"], agora)
                d["segundos"] += agora - ini
                d["chamadas"] += 1

    def _conferir_horarios(self, item: dict, agora: float) -> None:
        """1.1.0 (02/12/2026, titular): todo horario ISO que o robo grava na planilha (atualizado_em, Eventos.quando)
        e comparado com o carimbo real da chamada; diferenca acima de TOLERANCIA_S vira divergencia no cruzamento."""
        nome = (item.get("name") or "").lower()
        if "google_sheets" not in nome or not any(k in nome for k in ("update", "append", "batch")):
            return
        texto = json.dumps(item.get("input"), ensure_ascii=False)
        for m in RE_ISO.finditer(texto):
            try:
                t = datetime.fromisoformat(m.group(0)).timestamp()
            except ValueError:
                continue
            if t < self.t0 - TOLERANCIA_S:
                continue  # dado anterior a esta rodada (ex.: criado_em reescrito com a linha): nao foi gerado agora
            self.horarios_conferidos += 1
            dif = t - agora
            if abs(dif) > TOLERANCIA_S:
                self.horarios_divergentes.append({
                    "gravado": m.group(0), "real": datetime.fromtimestamp(agora).astimezone().isoformat(timespec="seconds"),
                    "diferenca_s": round(dif)})

    def resumo(self) -> dict:
        total = time.time() - self.t0
        soma = sum(d["segundos"] for d in self.etapas.values())
        hora = lambda t: time.strftime("%H:%M:%S", time.localtime(t))  # noqa: E731
        linhas = []
        for et in ORDEM:
            d = self.etapas.get(et)
            if d:
                linhas.append({"etapa": et, "inicio": hora(d["inicio"]), "fim": hora(d["fim"]),
                               "segundos": round(d["segundos"]), "chamadas": d["chamadas"]})
            else:
                linhas.append({"etapa": et, "inicio": "-", "fim": "-", "segundos": 0, "chamadas": 0})
        return {"partida": hora(self.t0), "total": round(total), "chamadas_total": round(soma),
                "modelo": round(max(total - soma, 0)), "etapas": linhas,
                "horarios": {"conferidos": self.horarios_conferidos, "divergentes": self.horarios_divergentes}}


def markdown(r: dict) -> str:
    out = ["", "## Tempos da rodada (medidos pelo vigia)", "",
           f"Partida {r['partida']} · total {r['total']} s · em chamadas aos sistemas {r['chamadas_total']} s · "
           f"modelo pensando/redigindo {r['modelo']} s.", "",
           "| etapa | início | fim | segundos | chamadas |", "|---|---|---|---|---|"]
    for l in r["etapas"]:
        if l["chamadas"]:
            out.append(f"| {l['etapa']} | {l['inicio']} | {l['fim']} | {l['segundos']} | {l['chamadas']} |")
    nao = [l["etapa"] for l in r["etapas"] if not l["chamadas"] and l["etapa"] != "outros"]
    if nao:
        out.append("")
        out.append("Sem chamada nesta rodada (dispensada ou não aplicável): " + ", ".join(nao) + ".")
    h = r.get("horarios") or {}
    if h.get("conferidos"):
        out.append("")
        div = h.get("divergentes") or []
        if not div:
            out.append(f"Horários gravados na planilha: {h['conferidos']} conferidos com o relógio do vigia, todos certos "
                       f"(tolerância de {TOLERANCIA_S // 60} min).")
        else:
            out.append(f"**Horários gravados na planilha que não batem com o relógio do vigia** ({len(div)} de "
                       f"{h['conferidos']}; tolerância de {TOLERANCIA_S // 60} min) — vale o horário real:")
            out.append("")
            out.append("| gravado pelo robô | horário real da gravação | diferença (s) |")
            out.append("|---|---|---|")
            for d in div:
                out.append(f"| {d['gravado']} | {d['real']} | {d['diferenca_s']} |")
    return "\n".join(out) + "\n"


def linha_log(r: dict) -> str:
    partes = [f"{l['etapa']}={l['segundos']}s/{l['chamadas']}" for l in r["etapas"] if l["chamadas"]]
    h = r.get("horarios") or {}
    extra = f" horarios={h.get('conferidos', 0)}/divergentes={len(h.get('divergentes') or [])}"
    return f"partida={r['partida']} " + " ".join(partes) + f" modelo={r['modelo']}s total={r['total']}s" + extra


def anexar_ao_cruzamento(pasta_pedidos: Path, pedido: str, r: dict, espera_s: int = 120) -> str:
    """Acrescenta a seção ao cruzamento.md da pasta do pedido (cópia local do Drive). Devolve o que aconteceu."""
    limite = time.time() + espera_s
    while time.time() < limite:
        pastas = [p for p in pasta_pedidos.glob(f"{pedido}*") if p.is_dir()]
        arq = pastas[0] / "cruzamento.md" if pastas else None
        if arq and arq.exists():
            texto = arq.read_text(encoding="utf-8", errors="replace")
            if "## Tempos da rodada (medidos pelo vigia)" in texto:
                return "ja_tinha"
            with arq.open("a", encoding="utf-8") as f:
                f.write(markdown(r))
            return "anexado"
        time.sleep(10)
    return "sem_cruzamento"
