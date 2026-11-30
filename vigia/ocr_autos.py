"""ocr_autos.py 1.0.0 - OCR local das paginas sem texto dos autos e leitura da CDA (Central de Analise OAB/PB).

Uso:
  py -I ocr_autos.py ocr <pasta_dos_autos>
      Le <pasta>/_texto/indice-texto.json, faz OCR (Tesseract por, 300 dpi) SO das paginas sem camada de
      texto (regra 12.33), regrava <doc>.txt com as paginas lidas marcadas [OCR] e anota no indice
      paginas_ocr / ocr_em / ocr_motor. Idempotente: pagina ja lida por OCR nao e relida.
  py -I ocr_autos.py cda <arquivo.pdf> [--principal-original CENTAVOS]
      Le a tabela da CDA da OAB/PB (Tipo, Ano, Vlr. Originario, Juros/Atualiz., Multa, IPCA, Total),
      confere cada linha (originario + juros + multa + IPCA = total), o TOTAL e o valor da certidao.
      Com --principal-original, rateia o IPCA proporcionalmente (decisao do Procurador, 30/11/2026):
      correcao_original = IPCA_total x principal_original / soma_dos_originarios (arredondado).

Estados da CDA (saida JSON, codigo de saida):
  CONFERE (0)                 tudo bate ao centavo
  CONFERE_ARREDONDAMENTO (0)  diferenca de ate 2 centavos por linha e no total (aceita; registrar no cruzamento)
  DIVERGE (2)                 alguma soma nao bate alem da tolerancia -> pendencia para o Procurador
  ILEGIVEL (3)                tabela nao lida -> pendencia para o Procurador
As imagens ficam so em C:\\dev\\central-analise-vigia\\trabalho (pasta permitida) e sao apagadas ao fim.
"""
import csv, io, json, os, re, shutil, subprocess, sys, tempfile, datetime
from pathlib import Path

VERSAO = "1.0.0"
TESS = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
TRABALHO = Path(r"C:\dev\central-analise-vigia\trabalho")
LEDGER = Path(r"C:\dev\central-analise-vigia\data\ledger\ocr-autos.jsonl")
MOTOR_OCR = "tesseract por psm4 300dpi"
TOL = 2  # centavos ("divergencia minima": arredondamento)
MIN_CHARS = 30

def _agora():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")

def _ledger(reg):
    try:
        LEDGER.parent.mkdir(parents=True, exist_ok=True)
        with LEDGER.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"em": _agora(), "versao": VERSAO, **reg}, ensure_ascii=False) + "\n")
    except Exception:
        pass

def _tess(png, psm="4", extra=()):
    r = subprocess.run([TESS, str(png), "-", "-l", "por", "--psm", psm, *extra],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=170)
    return r.stdout

def _render(pdf, idx, pasta, dpi=300):
    import pymupdf
    d = pymupdf.open(pdf)
    png = Path(pasta) / f"p{idx}.png"
    d[idx].get_pixmap(dpi=dpi).save(str(png))
    return png

def _tmp():
    TRABALHO.mkdir(parents=True, exist_ok=True)
    return tempfile.mkdtemp(prefix="ocr-", dir=str(TRABALHO))

# ---------------------------------------------------------------- ocr da pasta
def cmd_ocr(pasta):
    import pymupdf
    pasta = Path(pasta)
    idxf = pasta / "_texto" / "indice-texto.json"
    if not idxf.exists():
        print(json.dumps({"estado": "SEM_INDICE", "esperado": str(idxf)}, ensure_ascii=False)); return 3
    indice = json.loads(idxf.read_text(encoding="utf-8"))
    feitos, pulados = [], []
    td = _tmp()
    try:
        for doc, ent in indice.items():
            faltam = [p for p in ent.get("paginas_sem_texto", []) if p not in ent.get("paginas_ocr", [])]
            if not faltam:
                continue
            pdf = ent.get("pdf")
            if not pdf or not Path(pdf).exists():
                pulados.append({"doc": doc, "motivo": "pdf ausente"}); continue
            d = pymupdf.open(pdf)
            paginas = []
            for i, p in enumerate(d):
                n = i + 1
                txt = p.get_text()
                if n in faltam or len(txt.strip()) < MIN_CHARS and n in ent.get("paginas_sem_texto", []):
                    if n in ent.get("paginas_ocr", []):
                        txt = None  # mantem a leitura anterior
                    else:
                        txt = "[OCR]\n" + _tess(_render(pdf, i, td))
                paginas.append(txt)
            txtf = pasta / "_texto" / ent.get("txt", f"{doc}.txt")
            antigas = {}
            if txtf.exists():
                for m in re.finditer(r"--- pagina (\d+) ---\n(.*?)(?=\n--- pagina \d+ ---|\Z)", txtf.read_text(encoding="utf-8"), re.S):
                    antigas[int(m.group(1))] = m.group(2)
            corpo = "\n".join(f"--- pagina {k+1} ---\n{(t if t is not None else antigas.get(k+1, ''))}" for k, t in enumerate(paginas))
            txtf.write_text(corpo, encoding="utf-8")
            ent["paginas_ocr"] = sorted(set(ent.get("paginas_ocr", [])) | set(faltam))
            ent["ocr_em"] = _agora(); ent["ocr_motor"] = MOTOR_OCR; ent["chars"] = len(corpo)
            feitos.append({"doc": doc, "paginas": faltam})
        idxf.write_text(json.dumps(indice, ensure_ascii=False, indent=1), encoding="utf-8")
    finally:
        shutil.rmtree(td, ignore_errors=True)
    out = {"estado": "OK", "pasta": str(pasta), "ocr": feitos, "pulados": pulados}
    _ledger({"cmd": "ocr", **out})
    print(json.dumps(out, ensure_ascii=False)); return 0

# ---------------------------------------------------------------- cda
DIN = re.compile(r"R?\$?\s*(\d{1,3}(?:\.\d{3})*,\d{2})")

def _c(v):
    return int(v.replace(".", "").replace(",", ""))

def parse_tabela(texto):
    """Devolve (linhas, total_tabela, valor_certidao)."""
    linhas = []
    for ln in texto.splitlines():
        m = re.match(r"\s*(?:([A-Z]{2,4})\s+)?((?:19|20)\d{2})\b(.*)", ln)
        if not m:
            continue
        vals = [_c(v) for v in DIN.findall(m.group(3))]
        if len(vals) == 5:
            linhas.append({"tipo": m.group(1) or "", "ano": int(m.group(2)), "originario": vals[0], "juros": vals[1],
                           "multa": vals[2], "ipca": vals[3], "total": vals[4]})
    mt = re.search(r"TOTAL\s*R?\$?\s*(\d{1,3}(?:\.\d{3})*,\d{2})", texto)
    mv = re.search(r"inscri\S*\s+na\s+d\S*\s+ativa\s+de\s+R\$\s*(\d{1,3}(?:\.\d{3})*,\d{2})", texto, re.I)
    return linhas, (_c(mt.group(1)) if mt else None), (_c(mv.group(1)) if mv else None)

def avaliar(linhas, total_tab, valor_cert):
    if not linhas or total_tab is None:
        return "ILEGIVEL", ["tabela ou TOTAL nao lidos"]
    probs, maxdif = [], 0
    for l in linhas:
        dif = abs(l["originario"] + l["juros"] + l["multa"] + l["ipca"] - l["total"])
        maxdif = max(maxdif, dif)
        if dif > TOL:
            probs.append(f"{l['ano']}: soma da linha difere {dif} centavos")
    soma = sum(l["total"] for l in linhas)
    if abs(soma - total_tab) > TOL:
        probs.append(f"soma das linhas {soma} x TOTAL {total_tab}")
    maxdif = max(maxdif, abs(soma - total_tab))
    if valor_cert is not None:
        if abs(valor_cert - total_tab) > TOL:
            probs.append(f"TOTAL {total_tab} x valor da certidao {valor_cert}")
        maxdif = max(maxdif, abs(valor_cert - total_tab))
    if probs:
        return "DIVERGE", probs
    return ("CONFERE" if maxdif == 0 else "CONFERE_ARREDONDAMENTO"), []

def _cabecalho(png):
    """Confirma a ordem Juros antes de IPCA lendo a faixa do cabecalho (fundo cinza exige limiarizacao)."""
    from PIL import Image
    tsv = _tess(png, "11", ("tsv",))
    rows = list(csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE))
    h = [w for w in rows if "rigin" in (w.get("text") or "")]
    if not h:
        return False, ""
    top, hh = int(h[0]["top"]), int(h[0]["height"])
    im = Image.open(png).convert("L"); W, _ = im.size
    band = im.crop((0, max(0, top - hh), W, top + 2 * hh)).resize((W * 2, hh * 6)).point(lambda v: 255 if v > 110 else 0)
    bp = Path(png).with_name("cab.png"); band.save(bp)
    t = _tess(bp, "6")
    ij, ii = t.lower().find("juros"), t.upper().find("IPCA")
    return (ij >= 0 and ii > ij), t.splitlines()[0] if t else ""

def cmd_cda(pdf, principal_original=None):
    import pymupdf
    td = _tmp()
    try:
        d = pymupdf.open(pdf)
        melhor = None
        for i, p in enumerate(d):
            camada = p.get_text()
            fontes = []
            if len(camada.strip()) >= MIN_CHARS:
                fontes.append(("camada", camada, None))
            png = _render(pdf, i, td)
            for psm in ("4", "6"):
                fontes.append((f"ocr psm{psm}", _tess(png, psm), png))
            from PIL import Image
            binp = Path(td) / f"b{i}.png"
            Image.open(png).convert("L").point(lambda v: 255 if v > 150 else 0).save(binp)
            fontes.append(("ocr psm6 binarizado", _tess(binp, "6"), png))
            for nome, texto, pngf in fontes:
                linhas, tt, vc = parse_tabela(texto)
                est, probs = avaliar(linhas, tt, vc)
                cand = {"pagina": i + 1, "leitura": nome, "estado": est, "problemas": probs, "linhas": linhas,
                        "total_tabela": tt, "valor_certidao": vc, "_png": pngf}
                rank = {"CONFERE": 0, "CONFERE_ARREDONDAMENTO": 1, "DIVERGE": 2, "ILEGIVEL": 3}[est]
                if melhor is None or rank < melhor[0]:
                    melhor = (rank, cand)
                if rank == 0:
                    break
            if melhor and melhor[0] == 0:
                break
        r = melhor[1] if melhor else {"estado": "ILEGIVEL", "problemas": ["pdf sem paginas"], "linhas": []}
        pngf = r.pop("_png", None)
        if r["estado"].startswith("CONFERE"):
            ok, cab = (True, "camada de texto") if pngf is None else _cabecalho(pngf)
            r["cabecalho_confirmado"] = ok
            r["cabecalho_lido"] = cab
            if not ok:
                r["avisos"] = ["cabecalho nao lido: ordem padrao da CDA da OAB/PB assumida (Juros antes de IPCA) - conferir"]
            r["ipca_total"] = sum(l["ipca"] for l in r["linhas"])
            r["originario_total"] = sum(l["originario"] for l in r["linhas"])
            if principal_original is not None:
                base = r["originario_total"]
                po = int(principal_original)
                if po > base:
                    r["rateio"] = {"erro": f"principal_original {po} maior que a soma dos originarios {base}"}
                else:
                    co = round(r["ipca_total"] * po / base)
                    r["rateio"] = {"metodo": "proporcional", "principal_original": po, "originario_total": base,
                                   "ipca_total": r["ipca_total"], "correcao_original": co,
                                   "conta": f"{r['ipca_total']} x {po} / {base} = {co} (centavos)"}
        r.update({"arquivo": str(pdf), "versao": VERSAO, "motor_ocr": MOTOR_OCR})
    finally:
        shutil.rmtree(td, ignore_errors=True)
    _ledger({"cmd": "cda", "arquivo": str(pdf), "estado": r["estado"], "ipca_total": r.get("ipca_total"),
             "rateio": r.get("rateio")})
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return {"CONFERE": 0, "CONFERE_ARREDONDAMENTO": 0, "DIVERGE": 2}.get(r["estado"], 3)

IMAGENS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}

def cmd_texto(arq):
    """Texto de qualquer documento local (PDF ou imagem): camada de texto quando houver, OCR so onde faltar."""
    arq = Path(arq)
    if not arq.exists():
        print(json.dumps({"estado": "AUSENTE", "arquivo": str(arq)}, ensure_ascii=False)); return 3
    td = _tmp(); paginas = []
    try:
        if arq.suffix.lower() in IMAGENS:
            from PIL import Image
            png = Path(td) / "img.png"; Image.open(arq).convert("RGB").save(png)
            paginas.append({"pagina": 1, "ocr": True, "texto": _tess(png)})
        else:
            import pymupdf
            d = pymupdf.open(str(arq))
            for i, p in enumerate(d):
                t = p.get_text()
                if len(t.strip()) >= MIN_CHARS:
                    paginas.append({"pagina": i + 1, "ocr": False, "texto": t})
                else:
                    paginas.append({"pagina": i + 1, "ocr": True, "texto": _tess(_render(str(arq), i, td))})
    finally:
        shutil.rmtree(td, ignore_errors=True)
    out = {"estado": "OK", "arquivo": str(arq), "motor_ocr": MOTOR_OCR, "paginas": paginas}
    _ledger({"cmd": "texto", "arquivo": str(arq), "paginas_ocr": [p["pagina"] for p in paginas if p["ocr"]]})
    print(json.dumps(out, ensure_ascii=False, indent=1)); return 0

def main(a):
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # -I ignora PYTHONIOENCODING; saida sempre UTF-8
    except Exception:
        pass
    if len(a) >= 2 and a[0] == "ocr":
        return cmd_ocr(a[1])
    if len(a) >= 2 and a[0] == "cda":
        po = None
        if "--principal-original" in a:
            po = a[a.index("--principal-original") + 1]
        return cmd_cda(a[1], po)
    if len(a) >= 2 and a[0] == "texto":
        return cmd_texto(a[1])
    print(__doc__); return 1

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
