"""A data que o ato traz no corpo, para quando a epígrafe não a traz.

Lê só a linha de local e data ("Cidade, 14 de outubro de 2026.", também em números) e as datas por
extenso. "Homologado em" não é a data do ato. Se o corpo traz datas diferentes, nenhuma vale.
"""
import datetime as dt
import re

from data_extenso import datas_por_extenso
from vocabulario import MESES, normalizar_chave

# o local começa em maiúscula e não tem algarismo, para "Lei nº 5, 10/10/2020" não valer
LINHA_DE_LOCAL_E_DATA = re.compile(
    r"^[A-ZÀ-Ý(][^\d]{0,90}?,\s*(?i:(?:em|aos)\s+)?"
    r"(?:(?P<dia>\d{1,2})[º°]?\s+(?i:de)\s+(?P<mes>[A-Za-zçÇ]+)\s+(?i:de)\s+(?P<ano>\d{4})"
    r"|(?P<d>\d{1,2})/(?P<m>\d{1,2})/(?P<a>\d{4}))\s*\.?$")
NAO_E_A_DATA_DO_ATO = re.compile(r"homologad|publicad", re.I)


def _iso(ano, mes, dia):
    try:
        return dt.date(int(ano), int(mes), int(dia)).isoformat()
    except (TypeError, ValueError):
        return ""


def _data_da_linha(linha):
    achado = LINHA_DE_LOCAL_E_DATA.match(linha.strip())
    if not achado or NAO_E_A_DATA_DO_ATO.search(linha):
        return ""

    if achado["d"]:
        return _iso(achado["a"], achado["m"], achado["d"])

    return _iso(achado["ano"], MESES.get(normalizar_chave(achado["mes"])), achado["dia"])


def data_do_corpo(corpo):
    """AAAA-MM-DD, ou "" quando o corpo não traz uma data ou traz mais de uma."""
    datas = {_data_da_linha(linha) for linha in corpo.split("\n")} | set(datas_por_extenso(corpo))
    datas.discard("")
    return datas.pop() if len(datas) == 1 else ""
