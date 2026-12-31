"""A data que o ato traz no corpo, para quando a epígrafe não a traz.

Lê só a data que vem depois de um local ("Cidade, 14 de outubro de 2026.", também em números ou
por extenso). "Homologado em" não é a data do ato. Se o corpo traz datas diferentes, ou uma data
por extenso que se contradiz, nenhuma vale.
"""
import datetime as dt
import re

from data_extenso import achados_por_extenso
from vocabulario import MESES, normalizar_chave

# o local vai do começo da linha até a vírgula, sem algarismo ("Lei nº 5, 10/10/2020" não vale)
LINHA_DE_LOCAL_E_DATA = re.compile(
    r"^(?P<local>[^\d]{1,90}?,)\s*(?i:(?:em|aos)\s+)?"
    r"(?:(?P<dia>\d{1,2})[º°]?\s+(?i:de)\s+(?P<mes>[A-Za-zçÇ]+)\s+(?i:de)\s+(?P<ano>\d{4})"
    r"|(?P<d>\d{1,2})/(?P<m>\d{1,2})/(?P<a>\d{4}))\s*\.?$")
NAO_E_A_DATA_DO_ATO = re.compile(r"homologa|publicad", re.I)
FIM_DE_FRASE = re.compile(r"[.;:]\s|\n\s*\n")
# as palavras em minúsculas que um nome de lugar admite
LIGAM_NOMES = frozenset("de do da dos das e em aos".split())


def e_local(trecho):
    """Nome de lugar, gabinete ou palácio: uma frase comum tem palavras em minúsculas."""
    palavras = [p.strip("()[]–—-,“”\"") for p in trecho.split()]
    palavras = [p for p in palavras if p]
    return (bool(palavras) and palavras[0][0].isupper()
            and all(not p[0].islower() or p in LIGAM_NOMES or re.match("d['’‘]", p) for p in palavras))


def _iso(ano, mes, dia):
    try:
        return dt.date(int(ano), int(mes), int(dia)).isoformat()
    except (TypeError, ValueError):
        return ""


def _data_da_linha(linha):
    achado = LINHA_DE_LOCAL_E_DATA.match(linha.strip())
    if not achado or not e_local(achado["local"]):
        return ""

    if achado["d"]:
        return _iso(achado["a"], achado["m"], achado["d"])

    return _iso(achado["ano"], MESES.get(normalizar_chave(achado["mes"])), achado["dia"])


def _datas_das_linhas(corpo):
    anterior = ""
    for linha in corpo.split("\n"):
        if not linha.strip():
            continue
        # "Homologado em:" sozinho numa linha vale para a data da linha de baixo
        if not NAO_E_A_DATA_DO_ATO.search(f"{anterior} {linha}"):
            yield _data_da_linha(linha)
        anterior = linha if linha.rstrip().endswith(":") else ""


def _datas_de_fecho_por_extenso(corpo):
    """As datas por extenso precedidas de um local; None quando alguma se contradiz."""
    datas = set()
    for posicao, data in achados_por_extenso(corpo):
        frase = FIM_DE_FRASE.split(corpo[:posicao])[-1].strip()
        if NAO_E_A_DATA_DO_ATO.search(frase) or not (frase.endswith(",") and e_local(frase)):
            continue
        if not data:
            return None
        datas.add(data)
    return datas


def data_do_corpo(corpo):
    """AAAA-MM-DD, ou "" quando o corpo não traz uma data ou traz mais de uma."""
    por_extenso = _datas_de_fecho_por_extenso(corpo)
    if por_extenso is None:
        return ""
    datas = por_extenso | set(_datas_das_linhas(corpo))
    datas.discard("")
    return datas.pop() if len(datas) == 1 else ""
