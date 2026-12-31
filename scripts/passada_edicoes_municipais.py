"""Relê uma vez as edições das normas municipais publicadas e preenche `municipais/_edicoes.jsonl`.

Aqui, "passada" é um backfill: preenche o registro para o que foi publicado antes de ele existir. O nome
fica no script, no campo do registro e na pasta dos PDFs.

Não grava, altera nem apaga normas. Os PDFs ficam em `municipais/_fonte/_passada/`. Pode ser
interrompido: pula as edições já lidas com o classificador e o extrator atuais e tenta de novo as
"não lida". Para quando a fonte recusa o acesso. Termine com uma execução sem --limite, que tenta
todas as "não lida": com ele, só as primeiras são repetidas.

    uv run python -I scripts/passada_edicoes_municipais.py [--limite N]
    uv run python -I scripts/passada_edicoes_municipais.py --atualizar-impressoes   # sem rede

O segundo comando atualiza as edições "só impressões", pelos PDFs do disco.

Não estende `Coletor`: não grava normas, e `rodar()` ligaria o envio ao Internet Archive.
"""
import argparse
import collections
import datetime as dt
import hashlib
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import atualizar_impressoes_municipais as impressoes  # noqa: E402
import baixar_municipal as municipal  # noqa: E402
import registro_edicoes as registro  # noqa: E402
import ritmo  # noqa: E402
from auditar_municipal import metadados  # noqa: E402
from classificador_municipal import CLASSIFICADOR_SHA, classificar  # noqa: E402
from extrair_diario_municipal import SHA_EXTRATOR  # noqa: E402
from repositorios import LIGACOES, exigir_links  # noqa: E402

MARCA = f"{CLASSIFICADOR_SHA[:12]}-{SHA_EXTRATOR[:12]}"
RECUSAS = (401, 403, 429)


@dataclass
class Edicao:
    data: str
    shas_pdf: set = field(default_factory=set)  # None: norma antiga, sem sha256_pdf


def publicadas(municipais):
    """{fonte: Edicao} das normas que vieram de um diário (têm código identificador)."""
    busca = subprocess.run(["rg", "-l", "--follow", "--no-ignore", "--glob", "*.md", "--glob", "!_*",
                            "^codigo_identificador:", str(municipais)], capture_output=True, text=True)
    if busca.returncode not in (0, 1):
        raise RuntimeError(busca.stderr)
    edicoes = {}
    for caminho in busca.stdout.splitlines():
        meta = metadados(Path(caminho).read_text(encoding="utf-8"))
        if meta.get("fonte") and meta.get("data_publicacao"):
            edicao = edicoes.setdefault(meta["fonte"], Edicao(meta["data_publicacao"]))
            edicao.shas_pdf.add(meta.get("sha256_pdf"))
    return edicoes


def caminho_do_pdf(raiz, fonte):
    return raiz / "municipais/_fonte/_passada" / (hashlib.sha256(fonte.encode()).hexdigest() + ".pdf")


def baixar(fonte, pdf):
    """Uma tentativa só: o que falhar fica "não lida" e é tentado na próxima execução."""
    if pdf.exists():
        return
    pedido = urllib.request.Request(fonte, headers={"User-Agent": municipal.UA})
    try:
        with urllib.request.urlopen(pedido, timeout=300) as resposta:
            dados = resposta.read()
    except urllib.error.HTTPError as erro:
        if erro.code in RECUSAS:
            raise ritmo.AcessoNaoPermitido(f"a fonte recusou o acesso (HTTP {erro.code})", fonte)
        raise
    if not dados.startswith(b"%PDF"):
        raise RuntimeError("a edição não veio como PDF")
    pdf.parent.mkdir(parents=True, exist_ok=True)
    temporario = pdf.with_suffix(".tmp")
    temporario.write_bytes(dados)
    temporario.replace(pdf)


def situacao_das_normas(normas):
    """A pior entre as normas publicadas da edição."""
    situacoes = {norma.situacao for norma in normas}
    if situacoes & set(impressoes.PARA_REVISAO):
        return registro.RECONCILIACAO
    return registro.SO_IMPRESSOES if impressoes.A_ATUALIZAR in situacoes else registro.JA_ATUAL


def ler_edicao(raiz, fonte, edicao, municipios):
    """A linha do registro para uma edição publicada."""
    pdf = caminho_do_pdf(raiz, fonte)
    baixar(fonte, pdf)
    sha_pdf = hashlib.sha256(pdf.read_bytes()).hexdigest()
    if edicao.shas_pdf - {sha_pdf, None}:
        return {"fonte": fonte, "data_circulacao": edicao.data, "situacao": registro.PDF_DIFERENTE}
    atos = list(classificar(municipal.texto_do_pdf(str(pdf)), municipios, dt.date.fromisoformat(edicao.data)))
    # sem sha256_pdf não há como comparar as impressões: fica para a reconciliação
    situacao = (registro.RECONCILIACAO if None in edicao.shas_pdf
                else situacao_das_normas(impressoes.avaliar(pdf, fonte, edicao.data, raiz)))
    return registro.linha_da_edicao(fonte, edicao.data, situacao, atos)


def percorrer(raiz, edicoes, municipios, limite=None):
    municipais = raiz / "municipais"
    lidas = registro.carregar(municipais)
    pendentes = [fonte for fonte in sorted(edicoes) if lidas.get(fonte, {}).get("passada") != MARCA]
    # as "não lida" vão para o fim: uma falha permanente não ocupa a vaga de um --limite
    pendentes.sort(key=lambda fonte: lidas.get(fonte, {}).get("situacao") == registro.NAO_LIDA)
    print(f"{len(edicoes)} edições publicadas, {len(pendentes)} a ler", flush=True)
    for posicao, fonte in enumerate(pendentes[:limite], 1):
        try:
            linha = {**ler_edicao(raiz, fonte, edicoes[fonte], municipios), "passada": MARCA}
        except Exception as erro:  # a recusa de acesso é SystemExit e passa direto
            linha = {"fonte": fonte, "data_circulacao": edicoes[fonte].data,
                     "situacao": registro.NAO_LIDA, "motivo": str(erro)}
        registro.registrar(municipais, linha)
        print(f"{posicao}/{len(pendentes)} {linha['data_circulacao']}: {linha['situacao']}", flush=True)


def atualizar_impressoes(raiz):
    """Segundo passo: só as edições "só impressões", com a mesma conferência de antes de gravar."""
    municipais = raiz / "municipais"
    for fonte, linha in registro.carregar(municipais).items():
        if linha["situacao"] != registro.SO_IMPRESSOES:
            continue
        pdf = caminho_do_pdf(raiz, fonte)
        if not pdf.exists():
            print(f"sem o PDF no disco, rode a passada de novo: {fonte}", flush=True)
            continue
        try:
            normas = impressoes.avaliar(pdf, fonte, linha["data_circulacao"], raiz)
            situacao = situacao_das_normas(normas)
            if situacao == registro.SO_IMPRESSOES:
                impressoes.aplicar(normas, raiz)
                situacao = registro.JA_ATUAL
        except RuntimeError as erro:
            print(f"não atualizada: {fonte}: {erro}", flush=True)
            continue
        registro.registrar(municipais, {**linha, "situacao": situacao})
        print(f"{linha['data_circulacao']}: {situacao}", flush=True)


def relatar(linhas):
    """Os totais que a issue pede: por situação e, dos atos com erro, por motivo."""
    for situacao, total in collections.Counter(linha["situacao"] for linha in linhas).most_common():
        print(f"{total} edições {situacao}")
    motivos = collections.Counter(falha["erro"].split(", código ")[0]
                                  for linha in linhas for falha in linha.get("falhas", []))
    for motivo, total in motivos.most_common():
        print(f"{total} atos: {motivo}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--raiz", type=Path, default=Path(__file__).resolve().parent.parent)
    ap.add_argument("--limite", type=int, help="lê no máximo N edições nesta execução")
    ap.add_argument("--atualizar-impressoes", action="store_true")
    a = ap.parse_args()
    exigir_links(*(c for c in LIGACOES if c.startswith("municipais/")), raiz=a.raiz)
    municipais = a.raiz / "municipais"
    inicio = time.monotonic()
    if a.atualizar_impressoes:
        atualizar_impressoes(a.raiz)
    else:
        municipal.RAIZ = str(municipais)
        ritmo.registrar_paradas_em(os.path.join(municipais, "_falhas.jsonl"))
        municipios = dict(municipal.municipios_ibge())  # cópia: a comparação recarrega o original
        percorrer(a.raiz, publicadas(municipais), municipios, a.limite)
    relatar(registro.carregar(municipais).values())
    print(f"tempo: {(time.monotonic() - inicio) / 60:.1f} min")


if __name__ == "__main__":
    main()
