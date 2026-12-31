"""Lê datas escritas por extenso: "Aos treze dias do mês de outubro do ano de dois mil e vinte e seis".

Também aceita o dia ou o ano em algarismos ("aos 14 (quatorze) dias do mês de outubro de 2026").
O vocabulário é fechado: o que estiver fora dele não é lido.
"""
import datetime as dt
import re

from vocabulario import MESES, normalizar_chave

UNIDADES = {p: n for n, p in enumerate("um dois três quatro cinco seis sete oito nove".split(), 1)}
DE_10_A_19 = {p: n for n, p in enumerate(
    "dez onze doze treze quatorze quinze dezesseis dezessete dezoito dezenove".split(), 10)}
DEZENAS = {"vinte": 20, "trinta": 30, "quarenta": 40, "cinquenta": 50,
           "sessenta": 60, "setenta": 70, "oitenta": 80, "noventa": 90}
NUMEROS = {**UNIDADES, **DE_10_A_19, **DEZENAS, "catorze": 14, "primeiro": 1, "uma": 1, "duas": 2, "tres": 3}
NUMEROS.update({f"{d} e {u}": vd + vu for d, vd in DEZENAS.items()
                for u, vu in {**UNIDADES, "tres": 3}.items()})

# as formas compostas vêm primeiro: "vinte e um" antes de "vinte"
_NUMERO = "|".join(n.replace(" ", r"\s+") for n in sorted(NUMEROS, key=len, reverse=True))
DATA_POR_EXTENSO = re.compile(
    r"\b(?:aos?|no)\s+"
    rf"(?:(?P<dia>\d{{1,2}})[º°]?(?:\s*\(\s*(?P<conferencia>{_NUMERO})\s*\))?|(?P<dia_extenso>{_NUMERO})(?:\s*\(\s*(?P<conferencia_num>\d{{1,2}})\s*\))?)"
    r"\s+dias?\s+do\s+m[eê]s\s+de\s+(?P<mes>[a-zç]+)"
    r"(?:\s+do\s+ano)?\s+de\s+"
    rf"(?:(?P<ano>2\.?0\d\d|19\d\d)\b|dois\s+mil(?:\s+e\s+(?P<ano_extenso>{_NUMERO}))?\b(?!\s+e\s))"
    r"(?:\s*\(\s*(?P<numerica>\d\d/\d\d/\d\d\d\d)\s*\))?",
    re.I)


def _numero(palavras):
    return NUMEROS[" ".join(palavras.lower().split())]


def _iso(achado):
    """A data do trecho, ou "" quando ela não existe ou algarismos e palavras divergem."""
    mes = MESES.get(normalizar_chave(achado["mes"]))
    dia = int(achado["dia"]) if achado["dia"] else _numero(achado["dia_extenso"])
    if not mes or (achado["conferencia"] and _numero(achado["conferencia"]) != dia):
        return ""

    if achado["conferencia_num"] and int(achado["conferencia_num"]) != dia:
        return ""

    if achado["ano"]:
        ano = int(achado["ano"].replace(".", ""))
    else:
        ano = 2000 + (_numero(achado["ano_extenso"]) if achado["ano_extenso"] else 0)

    try:
        data = dt.date(ano, mes, dia)
    except ValueError:
        return ""

    return data.isoformat() if achado["numerica"] in (None, data.strftime("%d/%m/%Y")) else ""


def achados_por_extenso(texto):
    """(posição, data) de cada trecho por extenso; data "" quando ele se contradiz."""
    for achado in DATA_POR_EXTENSO.finditer(texto):
        # um parêntese depois do ano que não foi conferido é outra afirmação da fonte
        outro_parentese = texto[achado.end():].lstrip().startswith("(")
        yield achado.start(), "" if outro_parentese else _iso(achado)


def datas_por_extenso(texto):
    """As datas AAAA-MM-DD escritas por extenso no texto, na ordem em que aparecem."""
    return [data for _, data in achados_por_extenso(texto) if data]
