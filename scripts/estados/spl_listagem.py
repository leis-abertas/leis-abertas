"""Lê a listagem HTML da consulta de legislação da ALES (ES) e da ALESE (SE).

O coletor não usa a exportação CSV do site: ela não duplica as aspas de dentro da ementa, o que
desalinha as colunas, e é recusada acima de 1.000 registros (issue #37).
"""
import html
import re

INICIO_DE_ITEM = 'class="kt-widget5__item'
# sempre presente na página da consulta: distingue um ano sem normas de uma página de erro
MARCA_DA_CONSULTA = "ddl_ItensExibidos"
LINK = re.compile(r'href="norma\.aspx\?id=(\d+)[^"]*" class="kt-widget5__title">(.*?)</a>', re.S)
# o site não escapa aspas nem apóstrofos dentro do texto: ele só termina em ')">
EMENTA = re.compile(r"""onclick="EscutarTexto\('(.*?)'\)">""", re.S)
NUMERO_E_ANO = re.compile(r"n°\s*([^/]*?)\s*/\s*(\d{4})?")
TOTAL = re.compile(r"Localizada\(s\)\s*<strong>([\d.]+)</strong>")
# grau (U+00B0) ou anel (U+02DA) que o site escreve no lugar do indicador ordinal, só depois de "n"
FALSO_ORDINAL = re.compile(r"\b([Nn]\.?)[°˚]")


def corrigir_ordinal(texto):
    return FALSO_ORDINAL.sub(r"\1º", texto)


def _campo(bloco, rotulo):
    achado = re.search(rf"<span>{rotulo}:</span>\s*<span[^>]*>(.*?)</span>", bloco, re.S)
    return html.unescape(achado[1]).strip() if achado else ""


def _ler_item(bloco):
    link, ementa = LINK.search(bloco), EMENTA.search(bloco)
    titulo = NUMERO_E_ANO.search(html.unescape(link[2])) if link else None
    if not (titulo and ementa):
        raise ValueError("item da listagem em formato desconhecido")
    return {
        "cod": link[1],
        # sem separador de milhar nem zeros à esquerda: o título traz "n° 01" e "n° 3.737"
        "Numero": re.sub(r"(?<=\d)\.(?=\d)", "", titulo[1]).lstrip("0"),
        "Ano": titulo[2] or "",
        "Data": _campo(bloco, "Data"),
        "Ementa": html.unescape(ementa[1]).strip(),
        "Situação": _campo(bloco, "Situação"),
    }


def total_de_normas(pagina):
    """Quantas normas a consulta diz ter, somando todas as páginas."""
    achado = TOTAL.search(pagina)
    if not achado:
        raise ValueError("a página não informa o total de normas")
    return int(achado[1].replace(".", ""))


def ler_listagem(pagina):
    """Um dicionário por norma da página; ValueError se a página ou um item não for reconhecido."""
    if MARCA_DA_CONSULTA not in pagina:
        raise ValueError("a resposta não é a página da consulta")
    return [_ler_item(bloco) for bloco in pagina.split(INICIO_DE_ITEM)[1:]]
