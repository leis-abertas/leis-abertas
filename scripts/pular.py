"""Pula o teste quando falta algo que este repositório não traz: arquivo do acervo ou dependência."""

import contextlib
import os
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
# As normas, os originais e as provas ficam fora deste repositório.
ACERVO = frozenset(("constituicao.md", "estaduais", "federal", "jurisprudencia",
                    "municipais", "reguladores", "tratados"))
# Módulos dos pacotes do pyproject.toml; o test_pular.py confere se continuam iguais.
DEPENDENCIAS = frozenset(("PIL", "cssselect2", "fontTools", "html5lib", "lxml", "markdown_it",
                          "pdfminer", "pdfplumber", "pypdf", "reportlab", "tinycss2",
                          "webencodings"))


def _no_acervo(arquivo):
    if not isinstance(arquivo, (str, os.PathLike)):
        return None
    # abspath, e não resolve: as pastas do acervo podem ser links para os repositórios vizinhos.
    caminho = Path(os.path.abspath(arquivo))
    if not caminho.is_relative_to(RAIZ):
        return None
    relativo = caminho.relative_to(RAIZ)
    return relativo.as_posix() if relativo.parts and relativo.parts[0] in ACERVO else None


@contextlib.contextmanager
def pular_se_faltar():
    """Serve como `with` e como decorator; qualquer outro erro continua sendo erro."""
    try:
        yield
    except ModuleNotFoundError as erro:
        if erro.name not in DEPENDENCIAS:  # "pacote.sub" ausente é erro: o pacote está instalado
            raise
        raise unittest.SkipTest(f"dependência não instalada: {erro.name}") from erro
    except FileNotFoundError as erro:
        relativo = _no_acervo(erro.filename)
        if relativo is None:
            raise
        raise unittest.SkipTest(f"arquivo ausente neste repositório: {relativo}") from erro
