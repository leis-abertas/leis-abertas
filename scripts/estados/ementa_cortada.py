"""Completa, pelo texto da norma, a ementa que o site do ES e o de SE cortam em 255 caracteres (issue #56)."""
import html
import re

from spl_listagem import corrigir_ordinal

TAMANHOS_DO_CORTE = (254, 255)  # 254: o corte caiu num espaço, que a leitura tira
FIM_DE_FRASE = tuple('.!?;:"”)')
ANOTACAO = re.compile(r"\s*\*(?!\s*-).*$", re.S)  # "*Lei regulamentada"; "* -" abre um item da própria ementa
FIM_DE_BLOCO = re.compile(r"\n\s*\n|</p>|</td>|<br\s*/?>|<table[^>]*>", re.I)
TAG = re.compile(r"</?[a-zA-Z][^>]*>")
LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")


def foi_cortada(ementa):
    """Vale para a ementa como a fonte a dá: juntar os espaços a encurta."""
    return len(ementa) in TAMANHOS_DO_CORTE and not ementa.endswith(FIM_DE_FRASE)


def _texto_corrido(trecho):
    """Sem tags e sem a marcação do Markdown, com os espaços juntados."""
    trecho = html.unescape(TAG.sub("", LINK.sub(r"\1", trecho)))
    trecho = re.sub(r"\\(.)|\*|^\s*#+ ", r"\1", trecho)
    return corrigir_ordinal(" ".join(trecho.split()))


def _achar(ementa, blocos):
    """(bloco a partir da ementa, se o bloco continua depois dela) do primeiro bloco que a contém."""
    procurada = re.compile(re.escape(_texto_corrido(ementa)), re.I)
    for bloco in blocos:
        achado = procurada.search(bloco)
        if achado:
            return bloco[achado.start():], achado.end() < len(bloco)
    return None, False


def completar(ementa, corpo_md):
    """A ementa inteira, ou None quando o trecho do site não está no texto."""
    blocos = [_texto_corrido(b) for b in FIM_DE_BLOCO.split(corpo_md)]
    for tentativa in dict.fromkeys((ementa, ANOTACAO.sub("", ementa))):
        if not tentativa:  # só havia anotação: a busca vazia casaria com qualquer bloco
            continue
        inteira, continua = _achar(tentativa, blocos)
        if inteira:
            return ementa if tentativa == ementa and not continua else inteira
    return None
