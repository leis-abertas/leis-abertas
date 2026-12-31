"""O que muda o município da seção, num ato sem epígrafe. Sem rede."""
import datetime as dt
import unittest

from classificador_municipal import classificar

MUNICIPIOS = {"PR": {"lapa": "LAPA", "curitiba": "CURITIBA"}}
LAPA = "ESTADO DO PARANÁ\nPREFEITURA MUNICIPAL DA LAPA\n\n"
CURITIBA = "ESTADO DO PARANÁ\nMUNICÍPIO DE CURITIBA\n"
LEI = "LEI Nº {}, DE 1 DE MARÇO DE 2025\nArt. 1º Texto.\n"


def municipio_da_norma_seguinte(meio):
    """O município da lei sem cabeçalho que vem depois do ato; None quando ela é recusada."""
    blocos = (LAPA + LEI.format(1), meio, LEI.format(3))
    texto = "".join(f"{bloco}Código Identificador:D{i}\n" for i, bloco in enumerate(blocos))
    norma = list(classificar(texto, MUNICIPIOS, dt.date(2025, 6, 1)))[2].norma
    return norma and norma.municipio


class MunicipioDaSecao(unittest.TestCase):
    def test_entidade_sozinha_no_corpo_nao_muda_o_municipio(self):
        self.assertEqual("LAPA", municipio_da_norma_seguinte("PORTARIA Nº 1\nMUNICÍPIO DE CURITIBA\n"))
        self.assertEqual("LAPA", municipio_da_norma_seguinte("MUNICÍPIO DE CURITIBA\nPORTARIA Nº 1\n"))

    def test_cabecalho_no_inicio_do_ato_muda_o_municipio(self):
        for antes in ("", "\n\f\n"):
            with self.subTest(antes=antes):
                self.assertEqual("CURITIBA", municipio_da_norma_seguinte(antes + CURITIBA + "PORTARIA Nº 1\n"))

    def test_cabecalho_no_meio_do_ato_deixa_a_secao_em_duvida(self):
        for meio in ("PORTARIA Nº 1\n" + CURITIBA, LAPA + "PORTARIA Nº 1\nArt. 1º x.\n" + CURITIBA):
            with self.subTest(meio=meio):
                self.assertIsNone(municipio_da_norma_seguinte(meio))

    def test_municipio_fora_do_cadastro_no_meio_do_ato_tambem_gera_duvida(self):
        meio = "PORTARIA Nº 1\nESTADO DO PARANÁ\nMUNICÍPIO DE LUGAR NENHUM\n"
        self.assertIsNone(municipio_da_norma_seguinte(meio))

    def test_o_mesmo_municipio_no_meio_do_ato_nao_gera_duvida(self):
        self.assertEqual("LAPA", municipio_da_norma_seguinte("PORTARIA Nº 1\n" + LAPA))

    def test_novo_cabecalho_encerra_a_duvida(self):
        blocos = ("PORTARIA Nº 1\n" + CURITIBA, LAPA + LEI.format(2), LEI.format(3))
        texto = "".join(f"{bloco}Código Identificador:D{i}\n" for i, bloco in enumerate(blocos))
        atos = list(classificar(texto, MUNICIPIOS, dt.date(2025, 6, 1)))

        self.assertEqual(["LAPA", "LAPA"], [a.norma.municipio for a in atos[1:]])


if __name__ == "__main__":
    unittest.main()
