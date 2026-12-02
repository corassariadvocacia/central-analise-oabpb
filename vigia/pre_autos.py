"""pre_autos.py 1.0.0 (02/12/2026, decisao do titular): enquanto o robo le Cadastro, Gerador e Protheus, o VIGIA
adianta o download e a extracao (com OCR das pecas que importam) dos autos das execucoes achadas na lista JFPB.
Usa a mesma funcao da ponte (pje_cache.autos_texto, escopo "chave") e a mesma trava por processo: se o robo chamar
hub_pje_autos_texto do mesmo processo durante o download, a chamada dele espera e devolve tudo do cache.
Somente leitura no PJe (MNI, sem ciencia). Roda com o Python da ponte (C:\\dev\\edge-hub\\.venv), em segundo plano.
Uso: python pre_autos.py <ID-DO-PEDIDO> <numero> [<numero> ...]   -> grava data\\pre_autos\\<pedido>.json"""
import json, os, sys, time
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
BASE = Path.home() / ".central-analise"
SAIDA = RAIZ / "data" / "pre_autos"
MAX_PROCESSOS = 4
MAX_LOTES = 12          # 12 x 50 = 600 documentos por processo
MAX_OCR = 200           # paginas de OCR por chamada (o robo tem limite de 8; aqui nao ha tempo de MCP)
TEMPO_MAX_S = 25 * 60


def main() -> int:
    pedido, numeros = sys.argv[1], sys.argv[2:][:MAX_PROCESSOS]
    SAIDA.mkdir(parents=True, exist_ok=True)
    arq = SAIDA / f"{pedido}.json"
    out = {"versao": "1.0.0", "pedido": pedido, "inicio": datetime.now().astimezone().isoformat(timespec="seconds"),
           "processos": {}}
    t0 = time.time()
    try:
        cfg = json.loads((BASE / "mcp.json").read_text(encoding="utf-8"))["mcpServers"]["ponte-oab"]
        for k, v in (cfg.get("env") or {}).items():
            os.environ.setdefault(k, v)
        sys.path.insert(0, r"C:\dev\edge-hub")
        from edge_hub import pje_cache                    # noqa: E402
        from edge_hub.pje_mni import config, servico      # noqa: E402
        srv = servico.Ponte()
    except Exception as e:  # noqa: BLE001
        out["estado"] = "FALHOU"; out["erro"] = f"{type(e).__name__}: {e}"
        arq.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8"); return 0
    for n in numeros:
        res = []
        for _ in range(MAX_LOTES):
            if time.time() - t0 > TEMPO_MAX_S:
                res.append({"estado": "TEMPO_ESGOTADO"}); break
            try:
                r = pje_cache.autos_texto(srv, config.AUTOS_DIR, n, max_novos=50, escopo="chave", max_ocr=MAX_OCR)
            except Exception as e:  # noqa: BLE001
                r = {"estado": "ERRO", "erro": f"{type(e).__name__}: {e}"}
            res.append({k: r.get(k) for k in ("estado", "novos_baixados", "restantes_lote", "fora_do_escopo_total",
                                              "paginas_ocr_total", "ocr_pendente_total", "ocr_adiado_total",
                                              "tempo_s", "espera_trava_s", "erro")})
            if r.get("estado") != "LOTE" and not (r.get("ocr_pendente_total") or 0):
                break
        out["processos"][n] = res
        arq.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    out["estado"] = "OK"
    out["fim"] = datetime.now().astimezone().isoformat(timespec="seconds")
    out["tempo_s"] = round(time.time() - t0, 1)
    arq.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
