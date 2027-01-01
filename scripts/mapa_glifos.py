"""Corrige o mapa de caracteres (ToUnicode) defeituoso de fontes embutidas em PDFs.

Os glifos 00B1 a 00B6 são – — “ ” ‘ ’, mas algumas fontes os numeram em sequência, a partir
de U+2013 (no 00B1) ou de U+201C (no 00B3). Sem a correção, o pdftotext grava ― ‖ ‗ ‘ „ ‟ no
lugar das aspas. O travessão ou a
barra que o PDF imprime usa outro glifo e não muda.
"""
import contextlib
import logging
import re
import tempfile
from pathlib import Path

LOG = logging.getLogger("mapa_glifos")

FAIXA_DEFEITUOSA = re.compile(rb"<00(B1)>\s*<00(B[3-6])>\s*<2013>|<00(B3)>\s*<00(B[56])>\s*<201C>", re.I)
BLOCO_DE_FAIXAS = re.compile(rb"(\d+)(\s+beginbfrange\b)(.*?)(endbfrange)", re.S)
# (primeiro glifo, último glifo, caractere do primeiro)
FAIXAS_CORRETAS = ((0xB1, 0xB2, 0x2013), (0xB3, 0xB4, 0x201C), (0xB5, 0xB6, 0x2018))


def _faixas_entre(comeco, fim):
    return b"\n".join(b"<%04X> <%04X> <%04X>" % (inicio, min(ultimo, fim), caractere)
                      for inicio, ultimo, caractere in FAIXAS_CORRETAS if comeco <= inicio <= fim)


def _corrigir_bloco(bloco):
    quantidade, abertura, faixas, fecho = bloco.groups()
    defeituosa = FAIXA_DEFEITUOSA.search(faixas)
    if not defeituosa:
        return bloco[0]
    comeco, fim = (int(glifo, 16) for glifo in defeituosa.groups() if glifo)
    corretas = _faixas_entre(comeco, fim)
    faixas = faixas[:defeituosa.start()] + corretas + faixas[defeituosa.end():]
    return b"%d" % (int(quantidade) + corretas.count(b"\n")) + abertura + faixas + fecho


def corrigir_cmap(cmap):
    return BLOCO_DE_FAIXAS.sub(_corrigir_bloco, cmap)


def mapas_de_fontes(escritor):
    """Os ToUnicode de todo o documento, inclusive das fontes dentro de Form XObjects."""
    from pypdf.generic import DictionaryObject, StreamObject

    for objeto in escritor._objects:
        if isinstance(objeto, DictionaryObject) and "/ToUnicode" in objeto:
            mapa = objeto["/ToUnicode"].get_object()
            if isinstance(mapa, StreamObject):  # há fontes com um nome, como /Identity-H
                yield mapa


def _corrigir_mapas(escritor):
    mudou = False
    for mapa in mapas_de_fontes(escritor):
        atual = mapa.get_data()
        corrigido = corrigir_cmap(atual)
        if corrigido != atual:
            mapa.set_data(corrigido)
            mudou = True
    return mudou


def corrigir_pdf(origem, destino):
    """Grava em `destino` a cópia corrigida de `origem`. Sem o defeito, não grava e retorna False."""
    # sem o pypdf o ImportError sobe: seguir calado traria o defeito de volta
    from pypdf import PdfReader, PdfWriter

    try:
        escritor = PdfWriter(clone_from=PdfReader(origem))
        if not _corrigir_mapas(escritor):
            return False
        escritor.write(destino)
    except Exception as erro:  # o pypdf recusa PDFs que o pdftotext ainda lê
        LOG.warning("mapa de fontes não conferido em %s: %s", origem, erro)
        return False
    return True


@contextlib.contextmanager
def pdf_corrigido(origem):
    """O caminho que o pdftotext deve ler: a cópia corrigida, ou o original se não houver o defeito."""
    with tempfile.TemporaryDirectory() as pasta:
        copia = Path(pasta) / "corrigido.pdf"
        yield copia if corrigir_pdf(origem, copia) else Path(origem)
