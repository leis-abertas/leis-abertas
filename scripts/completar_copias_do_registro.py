"""Preenche o `copia_pdf` das entradas de `municipais/_reparos_colunas.json` que não o têm.

Usa a cópia que as normas da entrada já citam; senão, envia o PDF ao Internet Archive (é público).
Pode ser rodado de novo até preencher todas.

    uv run python -I scripts/completar_copias_do_registro.py
"""
import argparse
import fcntl
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import copia_original  # noqa: E402
import reconciliar_diarios_municipais as reconciliar  # noqa: E402


def pdf_da_entrada(raiz, entrada, manifesto):
    """O PDF em disco com o SHA-256 da entrada, pelo caminho dela ou pelo do manifesto."""
    for caminho in filter(None, (entrada.get("pdf"), manifesto.get("pdf"))):
        pdf = raiz / caminho
        if pdf.is_file() and reconciliar.digest(pdf) == entrada["sha256_pdf"]:
            return pdf
    return None


def url_da_entrada(raiz, entrada):
    arquivo = raiz / entrada["manifesto"]
    manifesto = json.loads(arquivo.read_text()) if arquivo.is_file() else {}
    pdf = pdf_da_entrada(raiz, entrada, manifesto)
    if not pdf:
        print(f"[aviso] PDF não encontrado em disco: {entrada['fonte']}", file=sys.stderr)
        return None
    arquivos = [d["arquivo"] for d in entrada["destinos"] if d["arquivo"].endswith(".md")]
    normas = [(raiz / a).read_text() for a in arquivos if (raiz / a).is_file()]
    uf = next((m[1] for m in (re.match(r"municipais/([A-Z]{2})/", a) for a in arquivos) if m), manifesto.get("uf"))
    return copia_original.url_da_copia(pdf.read_bytes(), normas, uf, entrada["data_circulacao"][:4], pdf.name)


def gravar_copia(ledger, identificador, url):
    """Relê sob a trava da reconciliação e altera só a entrada."""
    with ledger.with_suffix(".json.lock").open("a") as trava:
        fcntl.flock(trava, fcntl.LOCK_EX)
        registro = json.loads(ledger.read_text())
        for entrada in registro["reconciliacoes"]:
            if entrada["id"] == identificador:
                entrada["copia_pdf"] = url
                entrada.pop("pdf", None)
        reconciliar.salvar(ledger, registro)


def completar(raiz):
    """Devolve quantas entradas continuam sem cópia."""
    ledger = raiz / "municipais/_reparos_colunas.json"
    faltam = 0
    for entrada in json.loads(ledger.read_text())["reconciliacoes"]:
        if entrada.get("copia_pdf"):
            continue
        url = url_da_entrada(raiz, entrada)
        if url:
            gravar_copia(ledger, entrada["id"], url)
            print(f"{entrada['data_circulacao']}: {url}")
        else:
            faltam += 1
    return faltam


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--raiz", type=Path, default=reconciliar.REPO)
    raiz = ap.parse_args().raiz
    copia_original.ativar()
    return int(bool(completar(raiz)))


if __name__ == "__main__":
    raise SystemExit(main())
