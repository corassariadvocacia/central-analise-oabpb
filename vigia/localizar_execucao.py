"""Localiza execucoes de anuidades da OAB/PB na JFPB pelo nome do executado, na lista nominal mais recente
(MONITORAMENTO-TRIBUNAIS\\RELATORIO-EXECUCOES-ANUIDADES\\EXECUCOES-ANUIDADES-JFPB-*.xlsx). Sem IA, somente leitura.
Decisao do titular de 30/11/2026: 3a fonte obrigatoria antes de concluir "sem execucao".
Uso: py -I localizar_execucao.py "NOME COMPLETO DO ADVOGADO"   -> JSON
A lista tem data: execucao ajuizada depois dela nao aparece; o PJe autenticado continua obrigatorio."""
import json, re, sys, unicodedata, datetime as dt
from pathlib import Path
PASTA = Path(r"G:\Meu Drive\PROFISSIONAL\OAB-PROCURADOR\MONITORAMENTO-TRIBUNAIS\RELATORIO-EXECUCOES-ANUIDADES")
LIGA = {"DE", "DA", "DO", "DAS", "DOS", "E"}
def norm(s):
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z ]", " ", re.sub(r"\s+", " ", s)).split()
def chave(s): return [t for t in norm(s) if t not in LIGA and len(t) > 1]
def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # 01/12/2026: -I ignora PYTHONIOENCODING; saida sempre UTF-8
    except Exception:
        pass
    if len(sys.argv) < 2 or len(chave(sys.argv[1])) < 2:
        print(json.dumps({"estado": "NOME_INSUFICIENTE", "orientacao": "informe o nome completo (2 ou mais palavras)"})); return 2
    listas = sorted(PASTA.glob("EXECUCOES-ANUIDADES-JFPB-*.xlsx"))
    if not listas:
        print(json.dumps({"estado": "LISTA_AUSENTE", "pasta": str(PASTA)})); return 3
    arq = listas[-1]
    import openpyxl
    ws = openpyxl.load_workbook(arq, read_only=True, data_only=True)["Lista nominal"]
    linhas = ws.iter_rows(values_only=True); cab = [str(c) for c in next(linhas)]
    idx = {k: next(i for i, c in enumerate(cab) if c.startswith(k)) for k in ("Processo", "Vara", "Ajuizamento", "Executado", "Situa")}
    q = chave(sys.argv[1]); qs = " ".join(q); achados = []
    for row in linhas:
        for pessoa in str(row[idx["Executado"]] or "").split(","):
            p = chave(pessoa)
            if not p: continue
            if " ".join(p) == qs: tipo = "exato"
            elif set(q) <= set(p) or (len(set(q) & set(p)) >= max(3, len(q) - 1) and q[0] == p[0]): tipo = "provavel"
            else: continue
            achados.append({"processo": row[idx["Processo"]], "executado": pessoa.strip(), "coincidencia": tipo,
                            "vara": row[idx["Vara"]], "ajuizamento": row[idx["Ajuizamento"]], "situacao": row[idx["Situa"]]})
    data_lista = re.search(r"(\d{4}-\d{2}-\d{2})", arq.name).group(1)
    print(json.dumps({"estado": "ACHOU" if achados else "NADA_NA_LISTA", "lista": arq.name, "data_lista": data_lista,
                      "consultado_em": dt.datetime.now().isoformat(timespec="seconds"), "nome_consultado": sys.argv[1],
                      "achados": achados,
                      "aviso": f"lista de {data_lista}: execucao ajuizada depois nao aparece; confirme cada numero e a ausencia no PJe autenticado"},
                     ensure_ascii=False, default=str))
    return 0
if __name__ == "__main__":
    sys.exit(main())
