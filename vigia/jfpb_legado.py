"""jfpb_legado.py 1.0.0 (02/12/2026, decisao do titular): ponte para a consulta publica do PJe legado da JFPB
(pje.jfpb.jus.br, "sistema 1x") pela ponte-oab. O CAPTCHA e digitado pelo titular; o script nunca o resolve.
  preparar [--nome "NOME"]          abre a consulta (padrao: CNPJ da OAB/PB) e espera o titular digitar o codigo
  colher <aba> [--ate N]            le as paginas com checkpoint (retoma sozinho) e grava o indice JFPB-LEGADO-OAB.json
  buscar "NOME"                     procura no indice local, sem CAPTCHA (o que o robo usa em todo pedido)
Saida: uma linha JSON."""
import json
import os
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

PASTA = Path(r"G:\Meu Drive\PROFISSIONAL\OAB-PROCURADOR\MONITORAMENTO-TRIBUNAIS\RELATORIO-EXECUCOES-ANUIDADES")
INDICE = PASTA / "JFPB-LEGADO-OAB.json"
PARCIAL = Path(__file__).resolve().parent / "data" / "jfpb-legado-parcial.json"
LIGA = {"DE", "DA", "DO", "DAS", "DOS", "E"}
PAPEIS_OAB = re.compile(r"ORDEM DOS ADVOGADOS", re.I)
RE_CLASSE_EXEC = re.compile(r"EXECU|CUMPRIMENTO", re.I)   # execucao de titulo, execucao fiscal, embargos a execucao


def ambiente():
    cfg = json.loads((Path.home() / ".central-analise" / "mcp.json").read_text(encoding="utf-8"))["mcpServers"]["ponte-oab"]
    for k, v in (cfg.get("env") or {}).items():
        os.environ.setdefault(k, v)
    sys.path.insert(0, r"C:\dev\edge-hub")


def chave(s):
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode().upper()
    return [t for t in re.sub(r"[^A-Z ]", " ", s).split() if t not in LIGA and len(t) > 1]


def ler_parcial():
    try:
        return json.loads(PARCIAL.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"paginas": {}, "total": None}


def gravar_indice(parc, total):
    procs = {}
    for lista in parc["paginas"].values():
        for p in lista:
            procs[p["processo"]] = p
    PASTA.mkdir(parents=True, exist_ok=True)
    if INDICE.exists():
        INDICE.replace(INDICE.with_name(f"JFPB-LEGADO-OAB.bak-{datetime.now():%Y%m%d-%H%M%S}.json"))
    dados = {"fonte": "PJe legado da JFPB (pje.jfpb.jus.br/pjeconsulta) - consulta publica pelo CNPJ da OAB/PB",
             "colhido_em": datetime.now().astimezone().isoformat(timespec="seconds"), "total_informado": total,
             "paginas_lidas": len(parc["paginas"]), "lidos": len(procs), "completo": bool(total) and len(procs) >= total,
             "processos": sorted(procs.values(), key=lambda p: p["processo"])}
    INDICE.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    return dados


def buscar(nome):
    q = chave(nome)
    if len(q) < 2:
        return {"estado": "NOME_INSUFICIENTE"}
    if not INDICE.exists():
        return {"estado": "INDICE_AUSENTE", "orientacao": "rode jfpb_legado.py preparar e colher (CAPTCHA do titular)"}
    d = json.loads(INDICE.read_text(encoding="utf-8"))
    achados, outros = [], 0
    for p in d["processos"]:
        for parte in p.get("partes") or []:
            nome_p = re.sub(r"\s+e outros.*$", "", parte.get("nome") or "", flags=re.I)
            c = chave(nome_p)
            if not c or PAPEIS_OAB.search(nome_p):
                continue
            tipo = "exato" if c == q else ("provavel" if (set(q) <= set(c) and q[0] == c[0]) or
                                           (len(set(q) & set(c)) >= max(3, len(q) - 1) and q[0] == c[0]) else None)
            if tipo:
                oab = [x for x in p.get("partes") or [] if PAPEIS_OAB.search(x.get("nome") or "")]
                # minimizacao (LGPD): so execucoes de anuidade da OAB/PB e os embargos a elas; dos demais processos
                # (materia penal, outras partes), so a contagem
                relevante = RE_CLASSE_EXEC.search(p.get("classe") or "") and any(
                    (x.get("papel") or "").upper() in ("EXEQUENTE", "EMBARGADO", "EXEQUENTE/AUTOR") for x in oab)
                if not relevante:
                    outros += 1
                    continue
                achados.append({"processo": p["processo"], "parte": nome_p, "papel": parte.get("papel"),
                                "coincidencia": tipo, "classe": p.get("classe"), "orgao": p.get("orgao"),
                                "papel_oab": oab[0].get("papel") if oab else None, "ultimo_evento": p.get("ultimo_evento"),
                                "assunto": p.get("assunto")})
    return {"estado": "ACHOU" if achados else "NADA_NO_LEGADO", "indice_colhido_em": d.get("colhido_em"),
            "indice_completo": d.get("completo"), "indice_lidos": d.get("lidos"), "nome_consultado": nome,
            "achados": achados, "outros_processos_com_o_nome": outros,
            "aviso": "indice do PJe legado da JFPB (consulta publica pelo CNPJ da OAB/PB); execucao = classe de execucao "
                     "com a OAB/PB no papel de exequente"}


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "buscar":
        print(json.dumps(buscar(sys.argv[2] if len(sys.argv) > 2 else ""), ensure_ascii=False)); return 0
    ambiente()
    from edge_hub.servico import Hub
    from edge_hub import jfpb_legado
    hub = Hub()
    if cmd == "preparar":
        nome = sys.argv[sys.argv.index("--nome") + 1] if "--nome" in sys.argv else None
        r = jfpb_legado.preparar(hub, cnpj=None if nome else jfpb_legado.CNPJ_OABPB, nome=nome)
    elif cmd == "colher":
        aba = sys.argv[2]
        ate = int(sys.argv[sys.argv.index("--ate") + 1]) if "--ate" in sys.argv else None
        parc = ler_parcial()
        inicio = (max(map(int, parc["paginas"])) + 1) if parc["paginas"] else 1
        PARCIAL.parent.mkdir(parents=True, exist_ok=True)

        def ao_ler(pag, procs):
            parc["paginas"][str(pag)] = procs
            if pag % 5 == 0:
                PARCIAL.write_text(json.dumps(parc, ensure_ascii=False), encoding="utf-8")
        r = jfpb_legado.colher(hub, aba, inicio=inicio, ate=ate, ao_ler=ao_ler)
        PARCIAL.write_text(json.dumps(parc, ensure_ascii=False), encoding="utf-8")
        if r.get("estado") in ("OK", "PARCIAL"):
            parc["total"] = r.get("total_informado")
            g = gravar_indice(parc, r.get("total_informado"))
            r = {k: v for k, v in r.items() if k != "processos"} | {
                "indice": str(INDICE), "indice_lidos": g["lidos"], "indice_completo": g["completo"],
                "paginas_lidas": g["paginas_lidas"], "amostra": g["processos"][:2]}
    else:
        r = {"estado": "USO", "detalhe": __doc__}
    print(json.dumps(r, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
