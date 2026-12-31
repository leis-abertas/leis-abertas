"""Layouts no topo da página: o que passa a ser extraído e o que continua recusado. Sem rede nem pdftotext."""
import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject

sys.path.insert(0, str(Path(__file__).resolve().parent))
import extrair_diario_municipal as extrator  # noqa: E402

LARGURA, ALTURA, MEIO = 600, 840, 300


def vertical(x, y1, y2):
    return (x, y1, 1, y2-y1)


def horizontal(y, x1, x2):
    return (x1, y, x2-x1, 1)


def layout_de(*tracos):
    """Layout de um PDF de uma página só com os traços; y contado a partir do topo."""
    conteudo = DecodedStreamObject()
    conteudo.set_data("\n".join(f"{x} {ALTURA-y-h} {w} {h} re f" for x, y, w, h in tracos).encode())
    escritor = PdfWriter()
    pagina = escritor.add_blank_page(LARGURA, ALTURA)
    pagina[NameObject("/Contents")] = escritor._add_object(conteudo)
    with tempfile.TemporaryDirectory() as pasta:
        pdf = Path(pasta) / "pagina.pdf"
        escritor.write(pdf)
        return extrator.layout_vetorial(pdf)[0]


def texto_de(layout, *linhas, numero=1):
    """Texto da página de número dado, cujas linhas são (x, y, texto)."""
    ns = "{http://www.w3.org/1999/xhtml}"
    pagina = ET.Element(ns+"page", width=str(layout["largura"]), height=str(layout["altura"]))
    for x, y, texto in linhas:
        linha = ET.SubElement(pagina, ns+"line")
        palavra = ET.SubElement(linha, ns+"word", xMin=str(x), yMin=str(y), xMax=str(x+80), yMax=str(y+8))
        palavra.text = texto
    return extrator.texto_da_pagina(pagina, layout, numero)[0]


class QuadroNoTopo(unittest.TestCase):
    LINHAS = ((30, 42, "Referência"), (480, 38, "Publicado"), (30, 90, "Corpo"))
    REGUA = vertical(MEIO, 35, 66)

    def test_le_a_coluna_esquerda_antes_da_direita(self):
        self.assertEqual(texto_de(layout_de(self.REGUA), *self.LINHAS),
                         "Referência\nPublicado\nCorpo")

    def test_recusa_sem_a_regua(self):
        with self.assertRaisesRegex(RuntimeError, "duas colunas"):
            texto_de(layout_de(), *self.LINHAS)

    def test_traco_horizontal_na_regua_indica_tabela(self):
        layout = layout_de(self.REGUA, horizontal(50, 200, MEIO))
        self.assertEqual(layout["reguas_colunas"], [])

    def test_so_vale_no_topo_e_no_meio(self):
        for regua in (vertical(MEIO, 200, 231), vertical(MEIO-40, 35, 66)):
            self.assertEqual(layout_de(regua)["reguas_colunas"], [])

    def test_regua_baixa_demais_nao_vale(self):
        self.assertEqual(layout_de(vertical(MEIO, 35, 55))["reguas_colunas"], [])

    def test_traco_longe_da_regua_nao_a_anula(self):
        layout = layout_de(self.REGUA, horizontal(90, 26, 570), horizontal(50, 26, 200))
        self.assertEqual(len(layout["reguas_colunas"]), 1)

    def test_borda_central_em_pedacos_nao_e_regua(self):
        layout = layout_de(vertical(MEIO, 35, 65), vertical(MEIO, 65, 95))
        self.assertEqual(layout["reguas_colunas"], [])


class FimDeTabelaNoTopo(unittest.TestCase):
    LINHAS = ((30, 38, "TOTAL"), (480, 38, "480.000,00"))

    def tabela(self, interna, direita=570):
        return layout_de(vertical(26, 36, 44), vertical(interna, 36, 44), vertical(570, 36, 44),
                         horizontal(44, 26, direita))

    def test_le_na_largura_toda(self):
        self.assertRegex(texto_de(self.tabela(MEIO-4), *self.LINHAS), r"^TOTAL +480\.000,00$")

    def test_le_celula_com_bordas_que_continuam_abaixo_do_traco(self):
        layout = layout_de(vertical(26, 36, 300), vertical(MEIO-4, 36, 300), vertical(570, 36, 300),
                           horizontal(65, 26, 570))
        texto_de(layout, *self.LINHAS, (30, 52, "ITEM"), (480, 52, "1,00"))

    def test_recusa_caixa_alta_em_volta_de_duas_colunas(self):
        self.assert_recusada(layout_de(vertical(26, 36, 300), vertical(40, 36, 300), vertical(570, 36, 300),
                                       horizontal(300, 26, 570)))

    def test_recusa_borda_interna_que_nao_cobre_a_faixa(self):
        for interna in (vertical(MEIO-4, 50, 65), vertical(MEIO-4, 36, 50)):
            self.assert_recusada(layout_de(vertical(26, 36, 65), interna, vertical(570, 36, 65),
                                           horizontal(65, 26, 570)))

    def test_recusa_sem_a_borda_esquerda(self):
        self.assert_recusada(layout_de(vertical(MEIO-4, 36, 44), vertical(570, 36, 44), horizontal(44, 26, 570)))

    def test_nao_vale_fora_do_topo(self):
        layout = layout_de(vertical(26, 200, 208), vertical(MEIO-4, 200, 208), vertical(570, 200, 208),
                           horizontal(208, 26, 570))
        self.assertEqual(layout["tabelas_largura_total"], [])

    def test_recusa_faixa_pouco_acima_do_teto(self):
        self.assert_recusada(layout_de(vertical(26, 36, 76), vertical(MEIO-4, 36, 76), vertical(570, 36, 76),
                                       horizontal(76, 26, 570)))

    def assert_recusada(self, layout):
        with self.assertRaisesRegex(RuntimeError, "duas colunas"):
            texto_de(layout, *self.LINHAS)

    def test_recusa_com_borda_no_meio(self):
        self.assert_recusada(self.tabela(MEIO))

    def test_recusa_sem_borda_interna(self):
        self.assert_recusada(layout_de(vertical(26, 36, 44), vertical(570, 36, 44), horizontal(44, 26, 570)))

    def test_recusa_se_o_traco_nao_alcanca_a_borda_externa(self):
        self.assert_recusada(self.tabela(480, direita=500))


class CabecalhoERodape(unittest.TestCase):
    """O que sai do texto é o cabeçalho e o rodapé do diário, e não linhas da norma parecidas com eles."""

    URL = "www.diariomunicipal.com.br/famurs"
    PAGINAS = {"em pé": (LARGURA, ALTURA), "deitada": (ALTURA, LARGURA)}

    def extrair(self, *linhas, largura=LARGURA, altura=ALTURA):
        layout = {**layout_de(), "largura": largura, "altura": altura}
        return texto_de(layout, *linhas, numero=7).split("\n")

    def test_descarta_o_cabecalho(self):
        self.assertEqual(self.extrair((30, 10, "Paraná • Diário Oficial dos Municípios"),
                                      (30, 12, "ANO XVII | Nº 4375"), (30, 90, "Corpo")), ["Corpo"])

    def test_mantem_a_linha_da_norma_no_alto_da_pagina(self):
        for texto in ("no Diário Oficial dos Municípios", "ANO IV do programa"):
            self.assertEqual(self.extrair((30, 33, texto)), [texto])

    def test_descarta_a_url_e_o_numero_da_pagina(self):
        for nome, (largura, altura) in self.PAGINAS.items():
            with self.subTest(nome):
                self.assertEqual(self.extrair((30, 90, "Corpo"), (30, altura-23, self.URL), (500, altura-23, "7"),
                                              largura=largura, altura=altura), ["Corpo"])

    def test_mantem_no_pe_o_numero_que_nao_e_o_da_pagina(self):
        for nome, (largura, altura) in self.PAGINAS.items():
            with self.subTest(nome):
                self.assertEqual(self.extrair((30, altura-37, "2024"), (30, altura-23, self.URL),
                                              (500, altura-23, "7"), largura=largura, altura=altura), ["2024"])

    def test_mantem_o_valor_de_tabela_igual_ao_numero_da_pagina(self):
        self.assertEqual(self.extrair((30, ALTURA-37, "7"), (30, ALTURA-23, self.URL), (500, ALTURA-23, "7")), ["7"])

    def test_mantem_a_url_da_norma_no_pe_da_pagina(self):
        for texto in (self.URL, "https://www.diariomunicipal.com.br/amupe/pesquisar"):
            with self.subTest(texto):
                self.assertEqual(self.extrair((30, ALTURA-37, texto), (30, ALTURA-23, self.URL),
                                              (500, ALTURA-23, "7")), [texto])

    def test_recusa_a_pagina_cujo_rodape_traz_outro_numero(self):
        with self.assertRaisesRegex(RuntimeError, "duas colunas"):
            self.extrair((30, ALTURA-23, self.URL), (500, ALTURA-23, "8"))

    def test_numera_as_paginas_do_pdf_a_partir_de_um(self):
        def pdftotext(comando, **_):
            paginas = "".join(
                f'<page width="{LARGURA}" height="{ALTURA}">'
                + "".join(f'<line><word xMin="{x}" yMin="{y}" xMax="{x+80}" yMax="{y+8}">{texto}</word></line>'
                          for x, y, texto in ((30, 90, "Corpo"), (30, 817, self.URL), (500, 817, numero)))
                + "</page>" for numero in (1, 2))
            Path(comando[-1]).write_text(f'<html xmlns="http://www.w3.org/1999/xhtml">{paginas}</html>')

        layouts = json.dumps([layout_de()]*2).encode()
        with mock.patch.object(extrator.subprocess, "check_output", return_value=layouts), \
                mock.patch.object(extrator.subprocess, "run", pdftotext):
            self.assertEqual(extrator.texto_colunas("edicao.pdf"), "Corpo\n\f\nCorpo\n")


if __name__ == "__main__":
    unittest.main()
