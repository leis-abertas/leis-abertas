"""Completa, pelo texto da norma, a ementa que o site do ES e o de SE cortam em 255 caracteres (issue #56)."""
import html
import re
import unicodedata

from spl_listagem import corrigir_ordinal

TAMANHOS_DO_CORTE = (254, 255)  # 254: o corte caiu num espaço, que a leitura tira
FIM_DE_FRASE = tuple('.!?;:"”)')
ANOTACAO = re.compile(r"\s*\*(?!\s*-).*$", re.S)  # "*Lei regulamentada"; "* -" abre um item da própria ementa
FIM_DE_BLOCO = re.compile(r"\n\s*\n|</p>|</td>|<br\s*/?>|<table[^>]*>", re.I)
TAG = re.compile(r"</?[a-zA-Z][^>]*>")
LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
PALAVRA = re.compile(r"[^\W_ºª]+")
ABERTURA = "\"'“‘("


def foi_cortada(ementa):
    """Vale para a ementa como a fonte a dá: juntar os espaços a encurta."""
    return len(ementa) in TAMANHOS_DO_CORTE and not ementa.endswith(FIM_DE_FRASE)


def _texto_corrido(trecho):
    """Sem tags e sem a marcação do Markdown, com os espaços juntados."""
    trecho = html.unescape(TAG.sub("", LINK.sub(r"\1", trecho)))
    trecho = re.sub(r"\\(.)|\*|^\s*#+ ", r"\1", trecho)
    return corrigir_ordinal(" ".join(trecho.split()))


def _sem_acento(palavra):
    return "".join(c for c in unicodedata.normalize("NFD", palavra) if not unicodedata.combining(c)).casefold()


def _palavras(texto):
    """(palavra sem acento nem caixa, onde começa, onde termina) de cada palavra do texto."""
    return [(_sem_acento(p[0]), p.start(), p.end()) for p in PALAVRA.finditer(texto)]


def _posicao(procuradas, palavras):
    """Índice onde as palavras aparecem em sequência; a última pode estar cortada ao meio."""
    n = len(procuradas)
    for i in range(len(palavras) - n + 1):
        trecho = [p[0] for p in palavras[i:i + n]]
        if trecho[:-1] == procuradas[:-1] and trecho[-1].startswith(procuradas[-1]):
            return i
    return None


def _achar(ementa, blocos):
    """(bloco a partir da ementa, se o bloco continua depois dela) do primeiro bloco que a contém."""
    ementa = _texto_corrido(ementa)
    procuradas = [p[0] for p in _palavras(ementa)]
    if not procuradas:  # só havia anotação: não há o que procurar
        return None, False
    for bloco in blocos:
        palavras = _palavras(bloco)
        i = _posicao(procuradas, palavras)
        if i is None:
            continue
        inicio, ultima = palavras[i][1], palavras[i + len(procuradas) - 1]
        while ementa[0] in ABERTURA and inicio and bloco[inicio - 1] in ABERTURA:
            inicio -= 1
        continua = len(ultima[0]) > len(procuradas[-1]) or bool(bloco[ultima[2]:].strip())
        return bloco[inicio:], continua
    return None, False


def completar(ementa, corpo_md):
    """A ementa inteira, ou None quando o trecho do site não está no texto."""
    blocos = [_texto_corrido(b) for b in FIM_DE_BLOCO.split(corpo_md)]
    for tentativa in dict.fromkeys((ementa, ANOTACAO.sub("", ementa))):
        inteira, continua = _achar(tentativa, blocos)
        if inteira:
            return ementa if tentativa == ementa and not continua else inteira
    return None
