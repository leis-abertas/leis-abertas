"""Uma linha do diário é reconhecida pela base das palavras, não pelo topo."""
import unittest

from extrair_diario_municipal import linhas_palavras


class LinhasPalavras(unittest.TestCase):
    def test_travessao_fica_na_linha_da_epigrafe(self):
        # (xMin, yMin, xMax, yMax, texto): o travessão começa 1,87 pt antes das vizinhas
        palavras = [(40.0, 655.993, 90.0, 664.093, "011/2026"),
                    (94.0, 654.121, 98.0, 664.084, "–"),
                    (102.0, 655.993, 190.0, 664.093, "CMAS/ITACOATIARA")]
        self.assertEqual(["011/2026", "–", "CMAS/ITACOATIARA"], linhas_palavras(palavras).split())
        self.assertNotIn("\n", linhas_palavras(palavras))

    def test_linhas_proximas_continuam_separadas(self):
        # as caixas se sobrepõem, mas as bases diferem mais que a tolerância
        palavras = [(40.0, 100.0, 90.0, 108.0, "primeira"), (40.0, 102.0, 90.0, 110.0, "segunda")]
        self.assertEqual("primeira\nsegunda", linhas_palavras(palavras))


if __name__ == "__main__":
    unittest.main()
