"""A data do ato quando a epígrafe não a traz: local e data, por extenso e epígrafe quebrada."""
import datetime as dt
import unittest

from classificador_municipal import datar
from data_do_corpo import data_do_corpo

EDICAO = dt.date(2026, 10, 15)


class DataDoCorpo(unittest.TestCase):
    def test_formas_lidas(self):
        casos = {
            "ALTO ALEGRE DOS PARECIS/RO, 14 de outubro de 2026.": "2026-10-14",
            "Palácio Pérola do Mamoré,13 de outubro de 2026.": "2026-10-13",
            "(RO), 13 DE OUTUBRO DE 2026.": "2026-10-13",
            "SERINGUEIRAS, Estado do RO, em 15 de outubro de 2026.": "2026-10-15",
            "Em, 29 de dezembro de 2025": "2025-12-29",
            "PELOTAS, 30/12/2025.": "2025-12-30",
            "Buritis/RO, aos treze dias do\nmês de outubro do ano de dois mil e vinte e seis.": "2026-10-13",
            "Buritis, aos vinte\ne um dias do mês de outubro de dois mil e vinte\ne seis.": "2026-10-21",
            "São Felipe d'Oeste/RO, 13 de outubro de 2026.": "2026-10-13",
        }
        for corpo, esperada in casos.items():
            with self.subTest(corpo=corpo):
                self.assertEqual(esperada, data_do_corpo(corpo))

    def test_o_que_nao_e_lido(self):
        for corpo in ("HOMOLOGADO EM: 08/10/2026",
                      "Homologado em Porto Velho, 14 de outubro de 2026.",
                      "Art. 2º Os efeitos retroagem a 15 de outubro de 2026.",
                      "revoga a Lei nº 5, 10/10/2020",
                      "nos termos da Resolução de São Paulo, de 24 de maio de 2025.",
                      "Porto Velho, 24 de setembro de 2026.\nPorto Velho, 28 de agosto de 2026.",
                      "Homologado aos quatorze dias do mês de outubro de 2026.",
                      "Esta Lei entra em vigor no primeiro dia do mês de outubro de 2026.",
                      "Considerando a reunião realizada aos dez dias do mês de março de 2026,",
                      "Considerando o falecimento ocorrido nesta cidade, em 10 de outubro de 2026.",
                      "Aprovada pela Câmara Municipal, em 5 de outubro de 2026.",
                      "Homologado em:\nPorto Velho, 14 de outubro de 2026.",
                      "Buritis, aos treze dias do mês de outubro de dois mil e vinte e seis (2025).",
                      "Buritis, aos 14 (quinze) dias do mês de outubro de 2026.\nBuritis, 2 de outubro de 2026."):
            with self.subTest(corpo=corpo):
                self.assertEqual("", data_do_corpo(corpo))


class DataQueCompleta(unittest.TestCase):
    def data(self, titulo, resto):
        return datar(titulo, f"{titulo}\n{resto}", EDICAO).data

    def test_epigrafe_que_continua_na_linha_de_baixo(self):
        casos = (("DECRETO Nº 12170/GAB/2026 DE 15 DE", 'OUTUBRO DE 2026 "DISPÕE SOBRE', "2026-10-15"),
                 ("RESOLUÇÃO NO 29/2026/SGOV PORTO VELHO, 06", "DE AGOSTO DE 2026.", "2026-08-06"),
                 ("DECRETO Nº 72/2025, DE 29 DE DEZEMBRO", "DE 2025", "2025-12-29"))
        for titulo, abaixo, esperada in casos:
            with self.subTest(titulo=titulo):
                self.assertEqual(esperada, self.data(titulo, abaixo))

    def test_data_citada_na_ementa_nao_vale(self):
        self.assertEqual("", self.data("DECRETO Nº 9/2026", "Altera a lei de 5 de março de 2026."))

    def test_epigrafe_que_nao_e_completada(self):
        casos = (("DECRETO Nº 9/2026 ALTERA O DECRETO Nº 8, DE 15 DE", "MARÇO DE 2026, QUE DISPÕE"),
                 ("DECRETO Nº 9/2026 DE 31 DE", "FEVEREIRO DE 2026 DISPÕE"),
                 ("DECRETO Nº 9/2026 DE 15/10/2026", "BURITIS, 12/10/2026."),
                 ("DECRETO Nº 9/2026, DE 15 DE FEVEIRO DE 2026", "BURITIS, 12/02/2026."))
        for titulo, abaixo in casos:
            with self.subTest(titulo=titulo):
                self.assertEqual("", self.data(titulo, abaixo))

    def test_data_de_outro_ano_ou_posterior_a_publicacao_nao_vale(self):
        for linha in ("Cidade, 14 de outubro de 2025.", "Cidade, 16 de outubro de 2026."):
            with self.subTest(linha=linha):
                self.assertEqual("", self.data("DECRETO Nº 9/2026", linha))


if __name__ == "__main__":
    unittest.main()
