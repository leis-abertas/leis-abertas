"""A linha da câmara de vereadores não apaga o município do cabeçalho."""
import datetime as dt
import unittest

from classificador_municipal import SEM_MUNICIPIO, classificar

MUNICIPIOS = {"RS": {"glorinha": "GLORINHA", "lapa": "LAPA", "moreno": "MORENO"}}
ESTADO = "ESTADO DO RIO GRANDE DO SUL\n"
PREFEITURA = ESTADO + "PREFEITURA MUNICIPAL DE GLORINHA\n"
PORTARIA = "PORTARIA Nº 010/2026\nTexto.\n"
DECRETO = "DECRETO Nº 8.720/2026\nArt. 1º Texto.\n"


def municipios_dos_atos(*blocos):
    texto = "".join(f"{bloco}Código Identificador:A{i}\n" for i, bloco in enumerate(blocos))
    return [ato.municipio for ato in classificar(texto, MUNICIPIOS, dt.date(2026, 2, 16))]


class CamaraTest(unittest.TestCase):
    def test_camara_abaixo_da_prefeitura_mantem_o_municipio(self):
        for camara in ("CÂMARA MUNICIPAL DE VEREADORES", "CÂMARA DE VEREADORES"):
            with self.subTest(camara=camara):
                primeiro = PREFEITURA + camara + "\n"
                self.assertEqual(["GLORINHA", "GLORINHA"],
                                 municipios_dos_atos(primeiro + PORTARIA, "SECRETARIA\n" + DECRETO))
                self.assertEqual(["GLORINHA"], municipios_dos_atos(primeiro + DECRETO))

    def test_camara_que_nomeia_o_municipio_vale(self):
        casos = {"DE LAPA": "LAPA", "DE\nLAPA": "LAPA", "DO MORENO": "MORENO", "DA CIDADE DA LAPA": "LAPA",
                 "DO MUNICÍPIO DE\nLAPA": "LAPA"}
        for resto, municipio in casos.items():
            with self.subTest(resto=resto):
                bloco = f"{ESTADO}CÂMARA MUNICIPAL DE VEREADORES {resto}\n\n{DECRETO}"
                self.assertEqual(["GLORINHA", municipio], municipios_dos_atos(PREFEITURA + DECRETO, bloco))

    def test_municipio_fora_do_cadastro_nao_herda_o_anterior(self):
        for camara in ("CÂMARA DE VEREADORES DE NOVA IGUAL\n", "CÂMARA DE VEREADORES\n",
                       "PODER LEGISLATIVO\nCÂMARA DE VEREADORES\n"):
            with self.subTest(camara=camara):
                ato = list(classificar(f"{PREFEITURA}{DECRETO}Código Identificador:A\n"
                                       f"{ESTADO}{camara}{DECRETO}Código Identificador:B\n",
                                       MUNICIPIOS, dt.date(2026, 2, 16)))[1]
                self.assertEqual((None, SEM_MUNICIPIO), (ato.municipio, ato.erro))

    def test_nome_na_linha_de_baixo_num_ato_sem_epigrafe(self):
        bloco = ESTADO + "MUNICÍPIO DE LAPA\nCÂMARA MUNICIPAL DE VEREADORES DE\nLAPA\nEXTRATO\n"

        self.assertEqual(["LAPA", "LAPA"], municipios_dos_atos(bloco, "SECRETARIA\n" + DECRETO))


if __name__ == "__main__":
    unittest.main()
