"""Linha justificada e página em paisagem: o que passa a ser extraído e o que continua recusado. Sem rede."""
import tempfile
import unittest
from pathlib import Path

import xml.etree.ElementTree as ET

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject

from test_extrair_diario_topo import ALTURA, LARGURA, extrator, horizontal, layout_de, texto_de, vertical

# (x, y, texto): cada palavra tem 80 pt; os três vãos têm 70 pt
JUSTIFICADA = ((30, 500, "LINK"), (180, 500, "DE"), (330, 500, "ACESSO"), (480, 500, "ANEXOS:"))
ABAIXO = (30, 512, "https://exemplo")


class LinhaJustificada(unittest.TestCase):
    def assert_recusada(self, *linhas, layout=None):
        with self.assertRaisesRegex(RuntimeError, "duas colunas"):
            texto_de(layout or layout_de(), *linhas)

    def test_le_na_ordem_com_uma_line_por_palavra(self):
        texto = texto_de(layout_de(), *JUSTIFICADA, ABAIXO).split("\n")
        self.assertEqual(texto[0].split(), ["LINK", "DE", "ACESSO", "ANEXOS:"])
        self.assertEqual(texto[1], "https://exemplo")

    def test_recusa_vaos_desiguais(self):
        self.assert_recusada((30, 500, "a"), (115, 500, "b"), (330, 500, "c"), (480, 500, "d"))

    def test_recusa_duas_palavras(self):
        self.assert_recusada((30, 500, "esquerda"), (480, 500, "direita"))

    def test_recusa_linha_que_nao_vai_de_margem_a_margem(self):
        self.assert_recusada((30, 500, "a"), (180, 500, "b"), (330, 500, "c"))

    def test_recusa_colunas_com_calha_igual_aos_vaos(self):
        self.assert_recusada(*JUSTIFICADA, *[(x, 530, texto) for x, _, texto in JUSTIFICADA])

    def test_recusa_calha_com_recuo_na_coluna_direita(self):
        # a coluna direita começa em x diferentes (320 e 305), mas a esquerda termina em 285 nas duas linhas
        caixas = (((30, 140), (175, 285), (320, 430), (465, 575)),
                  ((30, 132), (152, 285), (305, 425), (445, 575)))
        linhas = [[(x1, y, x2, y+8, "x")] for y, linha in zip((500, 530), caixas) for x1, x2 in linha]
        with self.assertRaisesRegex(RuntimeError, "duas colunas"):
            extrair(layout_de(), linhas)

    def test_nao_libera_colunas_na_mesma_pagina(self):
        self.assert_recusada(*JUSTIFICADA, (30, 600, "esquerda"), (400, 600, "direita"))

    def test_nao_vale_em_pagina_com_regua(self):
        regua = layout_de(vertical(300, 100, 200))
        self.assert_recusada(*JUSTIFICADA, layout=regua)


def layout_girado(rotacao, *tracos):
    """Como layout_de, mas a página tem /Rotate; os traços são dados antes da rotação."""
    conteudo = "\n".join(f"{x} {ALTURA-y-h} {w} {h} re f" for x, y, w, h in tracos)
    escritor = PdfWriter()
    pagina = escritor.add_blank_page(LARGURA, ALTURA)
    fluxo = DecodedStreamObject()
    fluxo.set_data(conteudo.encode())
    pagina[NameObject("/Contents")] = escritor._add_object(fluxo)
    pagina.rotate(rotacao)
    with tempfile.TemporaryDirectory() as pasta:
        pdf = Path(pasta) / "girada.pdf"
        escritor.write(pdf)
        return extrator.layout_vetorial(pdf)[0]


class PaginaEmPaisagem(unittest.TestCase):
    # o pdftotext dá o tamanho sem rotação e as palavras nas coordenadas exibidas
    def ler(self, *palavras):
        return extrair(layout_girado(90), palavras)

    def test_le_cada_linha_de_tabela_em_sequencia(self):
        texto = self.ler([(380, 90, 418, 98, "PORTE")], [(424, 90, 470, 98, "MÉDIO")], [(30, 110, 90, 118, "LP")])
        self.assertEqual([l.split() for l in texto.split("\n")], [["PORTE", "MÉDIO"], ["LP"]])

    def test_dimensoes_sao_as_exibidas(self):
        layout = layout_girado(90)
        self.assertEqual((layout["largura"], layout["altura"]), (ALTURA, LARGURA))

    def test_reguas_seguem_a_rotacao(self):
        # um traço deitado no PDF, exibido, é a régua vertical no meio da página em paisagem
        layout = layout_girado(90, horizontal(ALTURA/2, 100, 300))
        (inicio, fim), = layout["reguas_colunas"]
        self.assertEqual(fim-inicio, 200)

    def test_recusa_texto_deitado(self):
        with self.assertRaisesRegex(RuntimeError, "deitado"):
            self.ler([(30, 90, 38, 150, "PORTE")])

    def test_recusa_texto_de_cabeca_para_baixo(self):
        with self.assertRaisesRegex(RuntimeError, "invertido"):
            self.ler([(200, 90, 260, 98, "primeira"), (130, 90, 190, 98, "segunda")])

    def test_recusa_as_outras_rotacoes(self):
        for rotacao in (180, 270):
            with self.subTest(rotacao), self.assertRaisesRegex(RuntimeError, "rotação"):
                layout_girado(rotacao)


def extrair(layout, linhas):
    ns = "{http://www.w3.org/1999/xhtml}"
    pagina = ET.Element(ns+"page", width=str(LARGURA), height=str(ALTURA))
    for palavras in linhas:
        linha = ET.SubElement(pagina, ns+"line")
        for x1, y1, x2, y2, texto in palavras:
            ET.SubElement(linha, ns+"word", xMin=str(x1), yMin=str(y1), xMax=str(x2), yMax=str(y2)).text = texto
    return extrator.texto_da_pagina(pagina, layout, 1)[0]


if __name__ == "__main__":
    unittest.main()
