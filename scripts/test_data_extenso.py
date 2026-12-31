"""Datas por extenso, nas formas que aparecem nos diários municipais."""
import unittest

from data_extenso import datas_por_extenso


class DatasPorExtenso(unittest.TestCase):
    def test_formas_lidas(self):
        casos = {
            "aos treze dias do mês de outubro do ano de dois mil e vinte e seis": "2026-10-13",
            "Aos vinte e um dias do mês de abril de dois mil e vinte e seis": "2026-04-21",
            "aos 14 (quatorze) dias do mês de outubro de 2026": "2026-10-14",
            "8 dias; no primeiro dia do mês de maio do ano de 2026": "2026-05-01",
            "aos 8 dias do mês de maio do\nano de 2.026": "2026-05-08",
            "Aos Quatorze (14) dias do mês de Outubro de 2026": "2026-10-14",
            "aos seis dias do mês de abril de dois mil e vinte e seis (06/04/2026)": "2026-04-06",
            "AOS TRINTA DIAS DO MÊS DE MARÇO DE DOIS MIL E VINTE E TRÊS": "2023-03-30",
        }
        for texto, esperada in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual([esperada], datas_por_extenso(texto))

    def test_o_que_nao_e_lido(self):
        for texto in ("aos 14 (quinze) dias do mês de outubro de 2026",  # algarismo diverge da palavra
                      "aos trinta dias do mês de fevereiro de 2026",  # dia que não existe
                      "aos vinte (21) dias do mês de outubro de 2026",
                      "aos quatro dias do mês de novembro de dois mil e nove (14/12/2009)",  # a fonte diverge
                      "aos trinta e nove dias do mês de maio de 2026",
                      "aos dez dias do mês de outubro de dois mil e tantos",  # ano fora do vocabulário
                      "aos dez dias do mês de setembo de 2026",
                      "no prazo de 30 (trinta) dias do mês de referência"):
            with self.subTest(texto=texto):
                self.assertEqual([], datas_por_extenso(texto))


if __name__ == "__main__":
    unittest.main()
