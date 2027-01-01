import tempfile
import unittest
from pathlib import Path
from unittest import mock

import comum
import corrigir_glifos as corrigir

# trechos como o pdftotext os dá sem a correção, e com ela
ORIGINAL = ("VII MOSTRA ―AMAZONAS, AQUI TEM SUS‖ na capital.\n"
            "que foi SUSPENSO ―SINE DIE, o processo em epígrafe\n"
            "―DISPÕE SOBRE A DECLARAÇÃO‖ (trinta por cento)‖. * Este artigo\n"
            "Joana D‘Arc e o ‗Programa‘ municipal\n")
CORRIGIDO = ("VII MOSTRA “AMAZONAS, AQUI TEM SUS” na capital.\n"
             "que foi SUSPENSO ―SINE DIE, o processo em epígrafe\n"
             "“DISPÕE SOBRE A DECLARAÇÃO” (trinta por cento)”. * Este artigo\n"
             "Joana D’Arc e o ‘Programa’ municipal\n")


class CorrigirGlifosTest(unittest.TestCase):
    def setUp(self):
        self.indice = corrigir.indexar([(ORIGINAL, CORRIGIDO)])

    def corrigido(self, texto):
        return corrigir.corrigir_norma(texto, self.indice)[0]

    def test_o_trecho_impresso_entre_aspas_volta_a_ter_aspas(self):
        self.assertEqual(self.corrigido("VII MOSTRA ―AMAZONAS, AQUI\nTEM SUS‖ na capital."),
                         "VII MOSTRA “AMAZONAS, AQUI\nTEM SUS” na capital.")

    def test_a_barra_que_o_pdf_imprime_continua(self):
        texto = "que foi SUSPENSO ―SINE DIE, o processo em epígrafe"
        self.assertEqual(corrigir.corrigir_norma(texto, self.indice), (texto, []))

    def test_aspas_simples_e_apostrofo(self):
        self.assertEqual(self.corrigido("Joana D‘Arc e o ‗Programa‘ municipal"), "Joana D’Arc e o ‘Programa’ municipal")

    def test_aspas_simples_da_segunda_forma_do_defeito(self):
        indice = corrigir.indexar([("o cargo de „VIGILANTE‟ e CPF‟s", "o cargo de ‘VIGILANTE’ e CPF’s")])
        self.assertEqual(corrigir.corrigir_norma("o cargo de „VIGILANTE‟ e CPF‟s", indice),
                         ("o cargo de ‘VIGILANTE’ e CPF’s", []))

    def test_titulo_cortado_no_cabecalho_e_no_h1(self):
        norma = '---\ntitulo: "DECRETO 18 ―DISPÕE"\nuf: "PE"\n---\n\n# DECRETO 18 ―DISPÕE\n\nDECRETO\n'
        self.assertEqual(self.corrigido(norma), norma.replace("―", "“"))

    def test_marcacao_do_markdown_nao_atrapalha(self):
        self.assertEqual(self.corrigido("(trinta por cento)‖. \\* Este artigo"), "(trinta por cento)”. \\* Este artigo")

    def test_o_que_nao_esta_no_pdf_fica_e_e_informado(self):
        texto = "outra norma qualquer ―sem origem‖ aqui"
        self.assertEqual(corrigir.corrigir_norma(texto, self.indice), (texto, ["―", "‖"]))

    def test_contexto_ambiguo_fica(self):
        indice = corrigir.indexar([("o ―SINE DIE do processo", "o “SINE DIE do processo"),
                                   ("o ―SINE DIE do processo", "o ―SINE DIE do processo")])
        self.assertEqual(corrigir.corrigir_norma("o ―SINE DIE do processo", indice)[1], ["―"])

    def test_recusa_textos_que_diferem_em_outra_coisa(self):
        with self.assertRaises(ValueError):
            corrigir.indexar([("abc", "abd")])

    def test_aspa_simples_sozinha_so_e_suspeita_nas_fontes_com_o_defeito(self):
        diario = 'fonte: "https://www-storage.voxtecnologia.com.br/?m=x"\nD‘Arc'
        self.assertTrue(corrigir.pode_ter_o_defeito(diario))
        self.assertFalse(corrigir.pode_ter_o_defeito('fonte: "https://sapl.al.am.leg.br/norma/1"\n‘x’'))

    def test_baixa_o_original_que_falta(self):
        fonte = "https://bancodeleis.alepa.pa.gov.br/a.pdf"
        with tempfile.TemporaryDirectory() as pasta, \
                mock.patch.object(comum.Rede, "get", return_value=(200, b"%PDF-1", "application/pdf")):
            originais = corrigir.Originais(pasta, raiz=Path(pasta))
            self.assertEqual(originais.pdf(fonte).read_bytes(), b"%PDF-1")


if __name__ == "__main__":
    unittest.main()
