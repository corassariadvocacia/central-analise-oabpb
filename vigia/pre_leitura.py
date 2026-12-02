"""pre_leitura.py 1.0.0 (01/12/2026, decisao do titular): o VIGIA le, antes de chamar o robo, o Cadastro da
Advocacia da inscricao do pedido e a lista de execucoes da JFPB pelo nome do Cadastro. O robo recebe o resultado
pronto e nao precisa rodar script nenhum (o P-20261201-008 parou porque o comando da lista pediu aprovacao).
Somente leitura; nunca derruba o vigia. Roda com o Python da ponte (C:\\dev\\edge-hub\\.venv).
Uso: python pre_leitura.py <ID-DO-PEDIDO>   -> uma linha JSON
Estados: OK | SEM_PEDIDO_LOCAL | CADASTRO_FALHOU (lista nao lida) | LISTA_FALHOU (cadastro lido)."""
import json, os, subprocess, sys, time
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
PEDIDOS_LOCAL = Path(r"G:\.shortcut-targets-by-id\1q4n3NTnepeb2dIHSHzh8ygc9E9OAC-1w\ACORDOS 2026\_CENTRAL-ANALISE\pedidos")
BASE = Path.home() / ".central-analise"


def inscricao_do_pedido(pedido: str):
    for _ in range(6):  # o Drive pode demorar a sincronizar a pasta recem-criada
        pastas = [p for p in PEDIDOS_LOCAL.glob(f"{pedido}*") if p.is_dir()]
        if pastas and (pastas[0] / "pedido.json").exists():
            return json.loads((pastas[0] / "pedido.json").read_text(encoding="utf-8")).get("inscricao")
        time.sleep(5)
    return None


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    pedido = sys.argv[1] if len(sys.argv) > 1 else ""
    out = {"versao": "1.2.0", "pedido": pedido, "quando": datetime.now().astimezone().isoformat(timespec="seconds")}
    insc = inscricao_do_pedido(pedido)
    if not insc:
        out["estado"] = "SEM_PEDIDO_LOCAL"
        print(json.dumps(out, ensure_ascii=False)); return 0
    out["inscricao"] = insc
    t0 = time.time()
    try:
        cfg = json.loads((BASE / "mcp.json").read_text(encoding="utf-8"))["mcpServers"]["ponte-oab"]
        for k, v in (cfg.get("env") or {}).items():
            os.environ.setdefault(k, v)
        sys.path.insert(0, r"C:\dev\edge-hub")
        from edge_hub.servico import Hub      # noqa: E402
        from edge_hub import leitores         # noqa: E402
        cad = leitores.ler_cadastro(Hub(), insc)
    except Exception as e:  # noqa: BLE001
        cad = {"estado": "ERRO", "erro": f"{type(e).__name__}: {e}"}
    out["cadastro"] = cad
    out["cadastro_tempo_s"] = round(time.time() - t0, 1)
    nome = cad.get("nome") if isinstance(cad, dict) else None
    if not nome:
        out["estado"] = "CADASTRO_FALHOU"
        print(json.dumps(out, ensure_ascii=False)); return 0
    try:
        p = subprocess.run(["py", "-I", str(RAIZ / "localizar_execucao.py"), nome], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=120, creationflags=0x08000000)
        out["lista_jfpb"] = json.loads(p.stdout.strip().splitlines()[-1])
        out["estado"] = "OK"
    except Exception as e:  # noqa: BLE001
        out["lista_jfpb"] = {"estado": "ERRO", "erro": f"{type(e).__name__}: {e}"}
        out["estado"] = "LISTA_FALHOU"
    # 1.1.0 (02/12/2026, titular): remessas da propria OAB/PB (cobrem o que a lista da JFPB ainda nao tem)
    try:
        p = subprocess.run(["py", "-I", str(RAIZ / "localizar_remessas.py"), nome, str(insc)], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=120, creationflags=0x08000000)
        out["remessas_oab"] = json.loads(p.stdout.strip().splitlines()[-1])
    except Exception as e:  # noqa: BLE001
        out["remessas_oab"] = {"estado": "ERRO", "erro": f"{type(e).__name__}: {e}"}
    # 1.2.0 (02/12/2026, titular): indice local do PJe legado da JFPB (pje.jfpb.jus.br), sem CAPTCHA no pedido
    try:
        p = subprocess.run(["py", "-I", str(RAIZ / "jfpb_legado.py"), "buscar", nome], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=120, creationflags=0x08000000)
        out["jfpb_legado"] = json.loads(p.stdout.strip().splitlines()[-1])
    except Exception as e:  # noqa: BLE001
        out["jfpb_legado"] = {"estado": "ERRO", "erro": f"{type(e).__name__}: {e}"}
    # 1.1.0 (02/12/2026, titular): PJe 1G autenticado pelo CPF do advogado como parte (CPF nunca sai do leitor)
    t1 = time.time()
    try:
        out["pje_cpf"] = leitores.pje_por_cpf(Hub(), insc)
    except Exception as e:  # noqa: BLE001
        out["pje_cpf"] = {"estado": "ERRO", "erro": f"{type(e).__name__}: {e}"}
    out["pje_cpf_tempo_s"] = round(time.time() - t1, 1)
    print(json.dumps(out, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
