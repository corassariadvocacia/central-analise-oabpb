"""localizar_remessas.py 1.0.0 (02/12/2026, decisao do titular): procura o advogado nas REMESSAS de execucoes da
propria OAB/PB (pastas LISTA_EXECUCOES_TESOURARIA\\<n>a REMESSA e listas finais de protocolo), pelo nome (nomes dos
arquivos de CDA/peticao e das pastas) e, quando a planilha tem a coluna, pela inscricao. Cobre o que a lista da JFPB
ainda nao tem (remessas protocoladas depois da data da lista). Leitura por script, sem IA, somente leitura.
Uso: py -I localizar_remessas.py "NOME COMPLETO" [INSCRICAO]   -> uma linha JSON
Estados: ACHOU | NADA_NAS_REMESSAS | SEM_REMESSAS | NOME_INSUFICIENTE"""
import datetime as dt
import json
import re
import sys
import unicodedata
from pathlib import Path

RAIZ_OAB = Path(r"G:\Meu Drive\PROFISSIONAL\OAB-PROCURADOR")
PASTAS = [RAIZ_OAB / "LISTA_EXECUCOES_TESOURARIA"]
LISTAS_XLSX = [RAIZ_OAB / "_staging-gerador", RAIZ_OAB / "LISTA_EXECUCOES_TESOURARIA"]
LIGA = {"DE", "DA", "DO", "DAS", "DOS", "E"}
RUIDO = {"CDA", "PETICAO", "GRU", "PAGA", "BOLETO", "COMPROVANTE", "PROTOCOLO", "GUIA", "GUIAS", "CUSTAS", "PDF",
         "OK", "REMESSA", "INICIAL", "CERTIDAO", "TERMO", "ACORDO", "PROCURACAO", "ATA", "POSSE", "CP"}
RE_REMESSA = re.compile(r"(\d{1,2})\s*[ªº°a]?\s*REMESSA", re.I)


def norm(s):
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z ]", " ", s).split()


def chave(s):
    return [t for t in norm(s) if t not in LIGA and t not in RUIDO and len(t) > 1]


def norm_insc(v):
    return re.sub(r"[^0-9A-Z]", "", str(v or "").upper()).lstrip("0")


def remessa_de(p: Path):
    for parte in [p.name, *[x.name for x in p.parents]]:
        m = RE_REMESSA.search(parte)
        if m:
            return f"{int(m.group(1))}a remessa"
    return None


def coincidencia(q, cand):
    if not cand:
        return None
    if cand == q:
        return "exato"
    if set(q) <= set(cand) and q[0] == cand[0]:
        return "provavel"
    if len(set(q) & set(cand)) >= max(3, len(q) - 1) and q[0] == cand[0]:
        return "provavel"
    return None


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    nome = sys.argv[1] if len(sys.argv) > 1 else ""
    insc = norm_insc(sys.argv[2]) if len(sys.argv) > 2 else ""
    q = chave(nome)
    if len(q) < 2:
        print(json.dumps({"estado": "NOME_INSUFICIENTE"})); return 2
    achados, vistos, fontes = [], set(), 0
    for raiz in PASTAS:
        if not raiz.exists():
            continue
        for p in raiz.rglob("*"):
            if p.suffix.lower() not in (".pdf", "") or not remessa_de(p):
                continue
            fontes += 1
            for cand_txt in (p.stem, p.parent.name):
                tipo = coincidencia(q, chave(cand_txt))
                if tipo:
                    k = (remessa_de(p), " ".join(chave(cand_txt)))
                    if k not in vistos:
                        vistos.add(k)
                        achados.append({"remessa": k[0], "coincidencia": tipo, "por": "nome",
                                        "nome_no_arquivo": cand_txt.strip(" _-"), "arquivo": str(p)})
                    break
    try:
        import openpyxl
        for base in LISTAS_XLSX:
            for f in base.rglob("*.xlsx"):
                if not RE_REMESSA.search(f.name) and "Consolidacao" not in f.name:
                    continue
                wb = openpyxl.load_workbook(f, read_only=True, data_only=True)
                for ws in wb.worksheets:
                    linhas = ws.iter_rows(values_only=True)
                    cab = None
                    for row in linhas:
                        cel = [str(c or "") for c in row]
                        if cab is None:
                            if any(norm(c)[:1] in (["EXECUTADO"], ["NOME"]) for c in cel):
                                cab = cel
                            continue
                        fontes += 1
                        i_nome = next((i for i, c in enumerate(cab) if norm(c)[:1] in (["EXECUTADO"], ["NOME"])), None)
                        i_insc = next((i for i, c in enumerate(cab) if norm(c)[:1] == ["INSCRICAO"]), None)
                        tipo = coincidencia(q, chave(cel[i_nome])) if i_nome is not None else None
                        por = "nome"
                        if insc and i_insc is not None and norm_insc(cel[i_insc]) == insc:
                            tipo, por = "exato", "inscricao"
                        if tipo:
                            achados.append({"remessa": remessa_de(f) or f.stem, "coincidencia": tipo, "por": por,
                                            "nome_no_arquivo": cel[i_nome] if i_nome is not None else None,
                                            "arquivo": f"{f} [{ws.title}]"})
    except Exception as e:  # noqa: BLE001  planilha ilegivel nao derruba a busca por nome dos arquivos
        achados.append({"aviso": f"planilha nao lida: {type(e).__name__}: {e}"})
    estado = "SEM_REMESSAS" if not fontes else ("ACHOU" if any("remessa" in a for a in achados) else "NADA_NAS_REMESSAS")
    print(json.dumps({"estado": estado, "versao": "1.0.0", "consultado_em": dt.datetime.now().isoformat(timespec="seconds"),
                      "nome_consultado": nome, "itens_varridos": fontes, "achados": achados,
                      "aviso": "remessas da propria OAB/PB (pastas e listas de protocolo); achado aqui = execucao ajuizada "
                               "ou a ajuizar: confirme o numero no PJe"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
