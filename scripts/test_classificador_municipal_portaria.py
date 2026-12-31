"""A ementa de uma portaria que cita uma lei no começo da linha não abre uma norma."""
import datetime as dt
import unittest

from classificador_municipal import cabecalho_normativo_pendente, classificar

MUNICIPIOS = {"RO": {"ariquemes": "ARIQUEMES"}}
SECAO = "ESTADO DE RONDÔNIA\nPREFEITURA MUNICIPAL DE ARIQUEMES\n\n"
PORTARIA = """SECRETARIA MUNICIPAL DE FAZENDA
PORTARIA Nº 915/2026
ALTERA  A  DISCRIMINAÇÃO  DOS  ELEMENTOS
DE   DESPESA   RELATIVOS   À   ABERTURA   DO
ORÇAMENTO PARA O EXERCÍCIO FINANCEIRO
DE  2026,  RESPEITADOS  O  ESTABELECIDO  NA
LEI Nº 2996 DE 29/12/2025 (LEI ORÇAMENTÁRIA
ANUAL   2026)   EM   FAVOR   DA   SECRETARIA
MUNICIPAL DE SAÚDE-SEMSAU.
RESOLVE:
Art.  1º  Fica  alterada  a  discriminação.
"""


def classificado(corpo):
    texto = f"{SECAO}{corpo}Código Identificador:A1\n"
    return next(classificar(texto, MUNICIPIOS, dt.date(2026, 10, 16)))


class PortariaTest(unittest.TestCase):
    def assert_nao_e_norma(self, corpo):
        ato = classificado(corpo)
        self.assertEqual((None, "", ""), (ato.norma, ato.erro, ato.cobertura))

    def test_portaria_que_cita_lei_na_ementa_nao_e_norma(self):
        self.assert_nao_e_norma(PORTARIA)

    def test_citacao_depois_de_numero_com_virgula(self):
        self.assert_nao_e_norma("PORTARIA Nº 1/2026\nNOS TERMOS DO ART. 5,\nLEI Nº 2996 DE 29/12/2025\n")

    def test_decreto_que_cita_portaria_continua_gravado(self):
        for portaria in ("PORTARIA Nº. 260/2022- MDR", "PORTARIA Nº. 260/2022"):
            with self.subTest(portaria=portaria):
                norma = classificado("CHUVAS INTENSAS    COBRADE 1.3.2.1.4, CONFORME\n"
                                     f"{portaria}\nDECRETO Nº. 3.454, DE 31 DE DEZEMBRO DE 2025.\n").norma
                self.assertEqual(("Decreto", "3454", "2025-12-31"), (norma.tipo_nome, norma.numero, norma.data))

    def test_lei_depois_da_portaria_continua_gravada(self):
        lei = "LEI Nº 8, DE 1 DE MARÇO DE 2026\nArt. 1º Texto."
        for antes in (PORTARIA + "SECRETARIA DE\n",
                      "PORTARIA Nº 1/2026\nFaço saber que eu sanciono a\n",
                      "PORTARIA Nº 1/2026\nNOMEIA SERVIDOR.\n"):
            with self.subTest(antes=antes):
                self.assertEqual(lei, classificado(antes + lei + "\n").norma.corpo)

    def test_cabecalho_depois_da_resolucao_da_portaria_segue_pendente(self):
        self.assertEqual("LEI Nº 8 citada,",
                         cabecalho_normativo_pendente(PORTARIA + "SECRETARIA DE\nLEI Nº 8 citada,"))


if __name__ == "__main__":
    unittest.main()
