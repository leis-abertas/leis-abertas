"""Atualiza as impressões das normas de uma edição cujo conteúdo não mudou; não consulta rede nem Git.

Gera cada norma de novo pelo PDF e, só quando ela sai igual à publicada, fora as impressões e o
baixado_em, troca as linhas sha256_classificador e sha256_extrator. Sem --aplicar, nenhuma norma é
alterada (o cache da extração é gravado ao lado do PDF). O sha256_texto_pdf vale para a edição
inteira: se o extrator mudar o texto de um só ato, nenhuma norma da edição é atualizada.
"""
import argparse
import difflib
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reconciliar_diarios_municipais as reconciliar  # noqa: E402
from auditar_municipal import metadados  # noqa: E402

IMPRESSOES = (b"sha256_classificador", b"sha256_extrator")
IGNORADOS = IMPRESSOES + (b"baixado_em",)

A_ATUALIZAR = "a atualizar"
JA_ATUAL = "já atual"
DIFERE = "difere"
OUTRO_CAMINHO = "gerada em outro caminho"
NAO_GERADA = "publicada e não gerada"
NAO_PUBLICADA = "gerada e não publicada"
PARA_REVISAO = (DIFERE, OUTRO_CAMINHO, NAO_GERADA)


@dataclass(frozen=True)
class Norma:
    situacao: str
    arquivo: str
    detalhe: str = ""
    anterior: bytes = b""
    nova: bytes = b""


def campos_do_cabecalho(linhas):
    """{índice da linha: campo} dos campos ignorados, só dentro do cabeçalho YAML."""
    campos = {}
    for indice, linha in enumerate(linhas[1:], 1):
        if linha.rstrip() == b"---":
            break
        campo = linha.split(b":", 1)[0]
        if campo in IGNORADOS:
            campos[indice] = campo
    return campos


def mascarar(conteudo):
    linhas = conteudo.splitlines(keepends=True)
    for indice, campo in campos_do_cabecalho(linhas).items():
        linhas[indice] = campo + b": *\n"
    return b"".join(linhas)


def trocar_impressoes(publicada, gerada):
    """A publicada com as linhas das impressões da gerada; o resto fica byte a byte."""
    linhas_geradas = gerada.splitlines(keepends=True)
    novas = {campo: linhas_geradas[i] for i, campo in campos_do_cabecalho(linhas_geradas).items()}
    linhas = publicada.splitlines(keepends=True)
    for indice, campo in campos_do_cabecalho(linhas).items():
        if campo in IMPRESSOES:
            linhas[indice] = novas[campo]
    return b"".join(linhas)


def linhas_diferentes(publicada, gerada):
    textos = [mascarar(c).decode("utf-8", "replace").splitlines() for c in (publicada, gerada)]
    diferencas = "\n".join(difflib.unified_diff(*textos, "publicada", "gerada", n=0, lineterm=""))
    return diferencas or "a diferença está só nas quebras de linha"


def comparar(arquivo, publicada, destino, gerada):
    if destino != arquivo:
        return Norma(OUTRO_CAMINHO, arquivo, "gerada em " + destino)
    if mascarar(publicada) != mascarar(gerada):
        return Norma(DIFERE, arquivo, linhas_diferentes(publicada, gerada))
    nova = trocar_impressoes(publicada, gerada)
    return Norma(JA_ATUAL if nova == publicada else A_ATUALIZAR, arquivo, anterior=publicada, nova=nova)


def exigir_mesmo_pdf(publicadas, sha_pdf):
    """Norma gravada a partir de outro PDF: nada da edição pode ser atualizado."""
    outras = [arquivo for arquivo, conteudo in publicadas.items()
              if metadados(conteudo.decode("utf-8")).get("sha256_pdf") != sha_pdf]
    if outras:
        raise RuntimeError("o sha256_pdf do PDF não é o gravado em: " + ", ".join(outras))


def avaliar(pdf, fonte, data, raiz):
    if not (raiz / "municipais/_indice/ibge-municipios.json").is_file():
        raise RuntimeError("cadastro IBGE local obrigatório; o comando não consulta rede")
    with tempfile.TemporaryDirectory() as saida:
        dados, manifesto = reconciliar.preparar(pdf, fonte, data, raiz, Path(saida))
        if not dados["anteriores"]:
            raise RuntimeError("nenhuma norma publicada com essa fonte; confira os links em municipais/")
        publicadas = {a["arquivo"]: (raiz / a["arquivo"]).read_bytes() for a in dados["anteriores"]}
        exigir_mesmo_pdf(publicadas, dados["sha256_pdf"])
        geradas = {a["codigo"]: (a["destino"], (manifesto.parent / a["destino"]).read_bytes())
                   for a in dados["acoes"] if a["acao"] == "gravar"}
    # o primeiro erro do código é a causa; os seguintes são consequência dela
    erros = {f.get("codigo"): f["erro"] for f in reversed(dados["falhas"])}
    normas = []
    for anterior in dados["anteriores"]:
        arquivo = anterior["arquivo"]
        if anterior["codigo"] in geradas:
            normas.append(comparar(arquivo, publicadas[arquivo], *geradas[anterior["codigo"]]))
        else:
            normas.append(Norma(NAO_GERADA, arquivo, erros.get(anterior["codigo"], "")))
    publicados = {a["codigo"] for a in dados["anteriores"]}
    normas += [Norma(NAO_PUBLICADA, destino) for codigo, (destino, _) in geradas.items() if codigo not in publicados]
    return normas


def aplicar(normas, raiz):
    mudancas = [n for n in normas if n.situacao == A_ATUALIZAR]
    for norma in mudancas:
        if (raiz / norma.arquivo).read_bytes() != norma.anterior:
            raise RuntimeError("norma mudou durante a comparação; repita: " + norma.arquivo)
    for norma in mudancas:
        destino = raiz / norma.arquivo
        temporario = destino.with_name(destino.name + ".tmp")
        temporario.write_bytes(norma.nova)
        temporario.replace(destino)


def relatar(normas, aplicado):
    for norma in normas:
        if norma.situacao not in (A_ATUALIZAR, JA_ATUAL):
            print(f"{norma.situacao}: {norma.arquivo}")
            if norma.detalhe:
                print(norma.detalhe)
    totais = {}
    for norma in normas:
        totais[norma.situacao] = totais.get(norma.situacao, 0) + 1
    print(", ".join(f"{total} {situacao}" for situacao, total in totais.items()))
    gravadas = totais.get(A_ATUALIZAR, 0)
    print(f"normas gravadas: {gravadas}" if aplicado else "nada gravado; use --aplicar para gravar")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pdf", type=Path, required=True)
    ap.add_argument("--fonte", required=True)
    ap.add_argument("--data", required=True, help="data oficial de circulação ISO")
    ap.add_argument("--raiz", type=Path, default=reconciliar.REPO)
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()
    try:
        normas = avaliar(a.pdf, a.fonte, a.data, a.raiz)
        if a.aplicar:
            aplicar(normas, a.raiz)
    except RuntimeError as erro:
        ap.error(str(erro))
    relatar(normas, a.aplicar)
    return int(any(n.situacao in PARA_REVISAO for n in normas))


if __name__ == "__main__":
    raise SystemExit(main())
