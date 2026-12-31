"""Em que pasta fica uma norma das séries divididas.

É a única fonte da regra: coletores, `dividir_pastas.py`, `corrigir_datas_invalidas.py`,
`reconverter.py` e `auditar.py` usam este módulo. O que não está em `SERIES` segue `<série>/<ano>/`.

`data` e `numero` distinguem duas situações: `""` é a fonte que não informa (`sem-mes/`,
`sem-numero/`); `None` é quem chama que esqueceu de passar, e dá erro.
"""
import re

POR_MES = {  # série -> campo do cabeçalho que dá o ano e o mês
    "reguladores/rfb": "data",
    "reguladores/anvisa/resolucoes": "data_publicacao",
    "reguladores/ms/portarias": "data_publicacao",
}
STF = "jurisprudencia/stf/controle-concentrado"
SC = "estaduais/SC/decretos"
SEM_ANO = "sem-ano"
SERIES = (*POR_MES, STF, SC)

_ANO = r"\d{4}|" + SEM_ANO
_DATA = re.compile(r"(\d{4})-(0[1-9]|1[0-2])-\d{2}")


def _exigir(valor, nome, serie):
    if valor is None:
        raise ValueError(f"{serie} exige o campo {nome}")
    return valor


def _faixa(numero):
    inicio = numero // 1000 * 1000
    return f"{inicio:04d}-{inicio + 999:04d}"


def _ano_e_mes(serie, ano, data):
    data = _exigir(data, POR_MES[serie], serie)
    if not data:
        return f"{_exigir(ano, 'ano', serie)}/sem-mes"
    partes = _DATA.fullmatch(data)
    if not partes:
        raise ValueError(f"data fora do formato AAAA-MM-DD: {data!r}")
    return f"{partes[1]}/{partes[2]}"


def _classe_do_stf(tipo, numero):
    classe = _exigir(tipo, "tipo", STF).lower()
    if not classe:
        raise ValueError("classe do STF vazia")
    if classe != "adi":
        return classe
    return f"{classe}/{_faixa_do_numero(numero, STF)}"


def _faixa_do_numero(numero, serie):
    # a fonte escreve alguns números como "1.735" ou "942."
    digitos = _exigir(numero, "numero", serie).replace(".", "")
    return _faixa(int(digitos)) if digitos.isdecimal() else "sem-numero"


def pasta(serie, ano=None, *, data=None, numero=None, tipo=None):
    """Pasta, relativa à raiz deste repositório, onde a norma é gravada."""
    if serie in POR_MES:
        return f"{serie}/{_ano_e_mes(serie, ano, data)}"
    if serie == STF:
        return f"{serie}/{_classe_do_stf(tipo, numero)}"
    ano = str(_exigir(ano, "ano", serie))
    if serie == SC and ano == SEM_ANO:
        return f"{serie}/{SEM_ANO}/{_faixa_do_numero(numero, serie)}"
    return f"{serie}/{ano}"


def serie_de(caminho):
    """A série dividida a que o `.md` pertence, ou None."""
    partes = str(caminho).split("/")
    for serie in SERIES:
        resto = partes[len(serie.split("/")):-1]
        if not str(caminho).startswith(serie + "/"):
            continue
        if serie == STF:
            return serie
        if serie == SC:  # os decretos com ano não são divididos
            return serie if resto[:1] == [SEM_ANO] else None
        # só reguladores/rfb/ tem outra estrutura, a <tipo>/<ano>/ do DOU; o resto é da série
        if serie != "reguladores/rfb" or not resto or re.fullmatch(_ANO, resto[0]):
            return serie
    return None


def ano_da_pasta(caminho):
    """O ano em que o `.md` está arquivado, com ou sem subpasta de mês ou de faixa."""
    for parte in reversed(str(caminho).split("/")[:-1]):
        if re.fullmatch(_ANO, parte):
            return parte
    return None


def pasta_esperada(caminho, campos):
    """Onde o `.md` de uma série dividida deve ficar, pelo cabeçalho; None fora das séries.

    Um campo ausente no cabeçalho é a fonte que não o informa.
    """
    serie = serie_de(caminho)
    if serie is None:
        return None
    return pasta(serie, ano_da_pasta(caminho), data=campos.get(POR_MES.get(serie), ""),
                 numero=campos.get("numero", ""), tipo=campos.get("tipo", ""))


def pasta_do_original(pasta_da_norma):
    """A pasta em `_fonte/` de uma norma de `estaduais/<UF>/<pasta_da_norma>/`: não tem faixa."""
    return re.sub(rf"(^|/){SEM_ANO}/[^/]+$", rf"\1{SEM_ANO}", pasta_da_norma)


def pasta_da_norma(uf, pasta_do_fonte, slug):
    """O contrário de `pasta_do_original`: o número do decreto vem do nome `dec-<n>-sem-ano-id…`."""
    if f"estaduais/{uf}/{pasta_do_fonte}" != f"{SC}/{SEM_ANO}":
        return pasta_do_fonte
    partes = slug.split("-")
    numero = "" if partes[1] == "sn" else partes[1]
    return pasta(SC, SEM_ANO, numero=numero).removeprefix(f"estaduais/{uf}/")
