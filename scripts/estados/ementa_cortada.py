"""Completa, pelo texto da norma, a ementa que o site do ES e o de SE cortam em 255 caracteres (#56 e #71)."""
import difflib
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
SEMELHANCA_MINIMA = 0.95
FOLGA = 3  # quanto o bloco pode ser mais curto que a ementa: além disso, o fim dela se perderia
ROTULO_DE_ARTIGO = re.compile(r"^(?:Art(?:igo)?\.?|§) ?\d+\.?[ºª°o]?(?:-[A-Z])?[ .\-–—]*", re.I)
FIM_DE_PERIODO = re.compile(r"[.!?:] (?=[A-ZÀ-Ü])")  # sem a maiúscula, seria abreviatura: "art. 3º", "S.A. fica"
OUTRA_REDACAO = re.compile(r"\((?:Nova )?redação dada|\(NR\)", re.I)  # artigo já alterado: não é a ementa
RESTO_DE_NUMERO = re.compile(r"(?:\.?\d)*")
ANCORAS = 3  # um trecho parecido tem de repetir, no lugar, uma das primeiras palavras da ementa
MILHAR = re.compile(r"(?<=\d)\.(?=\d{3})")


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


def _com_abertura(ementa, bloco, inicio):
    """Leva junto as aspas ou o parêntese com que a ementa começa."""
    while ementa[0] in ABERTURA and inicio and bloco[inicio - 1] in ABERTURA:
        inicio -= 1
    return inicio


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
        inicio = _com_abertura(ementa, bloco, inicio)
        continua = len(ultima[0]) > len(procuradas[-1]) or bool(bloco[ultima[2]:].strip())
        return bloco[inicio:], continua
    return None, False


def _numeros(texto):
    return re.findall(r"\d+", MILHAR.sub("", texto))


def _mesmos_numeros(ementa, trecho):
    """O último número da ementa pode ter sido cortado ao meio."""
    da_ementa, do_trecho = _numeros(ementa), _numeros(trecho)
    if len(da_ementa) != len(do_trecho):
        return False
    if da_ementa and re.search(r"\d$", ementa):
        do_trecho[-1] = do_trecho[-1][:len(da_ementa[-1])]
    return da_ementa == do_trecho


def _inicios(procuradas, palavras):
    for i in range(len(palavras)):
        if any(i + k < len(palavras) and palavras[i + k][0] == p for k, p in enumerate(procuradas[:ANCORAS])):
            yield i


def _comparar(chave, palavras):
    """(semelhança, onde acaba no bloco o trecho do mesmo tamanho da ementa)."""
    trecho, lidas = "", []
    for palavra, comeco, _ in palavras:
        if len(trecho) >= len(chave):
            break
        trecho += (" " if trecho else "") + palavra
        lidas.append((len(trecho) - len(palavra), comeco))
    comparador = difflib.SequenceMatcher(None, chave, trecho[:len(chave)], autojunk=False)
    if len(trecho) < len(chave) - FOLGA or comparador.quick_ratio() < SEMELHANCA_MINIMA:
        return 0, 0
    na_chave, no_trecho = comparador.get_matching_blocks()[-2:][0][:2]
    alcance = min(no_trecho + len(chave) - na_chave, len(trecho))
    na_palavra, comeco = [p for p in lidas if p[0] < alcance][-1]
    return comparador.ratio(), comeco + alcance - na_palavra


def _comeco_do_periodo(bloco, inicio):
    """Quando o trecho começa no meio da frase ("elevado"), volta até onde ela começa ("Fica elevado")."""
    if not bloco[inicio].islower():
        return inicio
    rotulo = ROTULO_DE_ARTIGO.match(bloco)
    pontos = [p.end() for p in FIM_DE_PERIODO.finditer(bloco, rotulo.end() if rotulo else 0, inicio)]
    return pontos[-1] if pontos else (rotulo.end() if rotulo else 0)


def _inteira(trecho):
    """Falso quando o texto segue em incisos ou já é a redação de uma alteração."""
    return not trecho.endswith(":") and not OUTRA_REDACAO.search(trecho)


def _achar_parecida(ementa, blocos):
    """O bloco a partir do trecho mais parecido com a ementa e com os mesmos números, ou None."""
    ementa = _texto_corrido(ementa)
    procuradas = [p[0] for p in _palavras(ementa)]
    chave = " ".join(procuradas)
    melhor, achado = 0, None
    for bloco in blocos:
        palavras = _palavras(bloco)
        for i in _inicios(procuradas, palavras):
            semelhanca, fim = _comparar(chave, palavras[i:])
            if semelhanca < SEMELHANCA_MINIMA or semelhanca <= melhor:  # no empate fica o primeiro
                continue
            fim = RESTO_DE_NUMERO.match(bloco, fim).end()  # o trecho não pode partir um número
            if _mesmos_numeros(ementa, bloco[palavras[i][1]:fim]):
                inicio = _comeco_do_periodo(bloco, _com_abertura(ementa, bloco, palavras[i][1]))
                melhor, achado = semelhanca, bloco[inicio:]
    if not achado or achado[0].islower() or achado[0].isdigit() or not _inteira(achado):
        return None  # sem um começo de frase seguro ou sem o fim, fica para o _falhas.jsonl
    return achado


def completar(ementa, corpo_md):
    """A ementa inteira, ou None quando o trecho do site não está no texto."""
    blocos = [_texto_corrido(b) for b in FIM_DE_BLOCO.split(corpo_md)]
    for tentativa in dict.fromkeys((ementa, ANOTACAO.sub("", ementa))):
        inteira, continua = _achar(tentativa, blocos)
        if inteira:
            return ementa if tentativa == ementa and not continua else inteira
    return _achar_parecida(ANOTACAO.sub("", ementa), blocos)
