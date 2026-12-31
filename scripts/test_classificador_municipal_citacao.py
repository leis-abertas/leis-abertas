"""Uma lei citada no começo da linha, continuando uma frase, não é epígrafe."""
import datetime as dt
import unittest

from classificador_municipal import PENDENTE, classificar

MUNICIPIOS = {"PE": {"paulista": "PAULISTA"}}
SECAO = "ESTADO DE PERNAMBUCO\nPREFEITURA MUNICIPAL DE PAULISTA\n\n"
# trechos dos atos 6741C152 (Paulista) e DC1A1F13 (Terra Nova)
EXTRATO_COM_TRAVESSAO = """EXTRATO DA CARTA CONTRATO Nº 002/2026
FONTE:   17190000   –   TRANSFERENCIAS   DA   POLÍTICA
NACIONAL  ALDIR  BLANC  DE  FOMENTO  A  CULTURA –
LEI N° 14.399/2022.
PRAZO(S): Vigência de 06 (seis) meses, contados de 13 de fevereiro
de 2026 a 12 de fevereiroo de 2027.
"""
EXTRATO_COM_DA = """EXTRATO DE CONTRATO N° 056/2026
PARECERES, DE ACORDO COM AS DETERMINAÇÕES DA
LEI Nº 14.133/2021, A TODAS AS SECRETARIAS E ÓRGÃOS
COMPONENTES    DA    ESTRUTURA    DO    MUNICÍPIO    E
"""
LEI = "LEI Nº 8, DE 1 DE MARÇO DE 2026\nArt. 1º Texto."


def atos(*blocos):
    texto = SECAO + "".join(f"{bloco}\nCódigo Identificador:A{i}\n" for i, bloco in enumerate(blocos))
    return list(classificar(texto, MUNICIPIOS, dt.date(2026, 5, 14)))


class CitacaoTest(unittest.TestCase):
    def assert_nao_e_norma(self, corpo):
        ato = atos(corpo)[0]
        self.assertEqual((None, "", ""), (ato.norma, ato.erro, ato.cobertura))

    def assert_grava(self, antes, titulo):
        norma = atos(f"{antes}\n{titulo}\nDispõe sobre o tema.")[0].norma
        self.assertIsNotNone(norma, antes)
        self.assertTrue(norma.corpo.startswith(titulo), norma.corpo)

    def test_citacao_nos_dois_atos_da_issue_nao_e_norma(self):
        for extrato in (EXTRATO_COM_TRAVESSAO, EXTRATO_COM_DA):
            with self.subTest(extrato=extrato):
                self.assert_nao_e_norma(extrato)

    def test_citacao_com_data_e_com_conectivo_minusculo_nao_e_norma(self):
        for antes in ("AUTORIZADO PELO ART. 4º DA", "previstos no Art. 156 da"):
            with self.subTest(antes=antes):
                self.assert_nao_e_norma(f"EXTRATO\n{antes}\nLEI Nº 1044 DE 22 DE DEZEMBRO DE 2025\n")

    def test_citacao_depois_de_preposicao_e_artigo_nao_e_norma(self):
        for antes in ("DE ACORDO  COM  A", "CONFORME A"):
            with self.subTest(antes=antes):
                self.assert_nao_e_norma(f"EXTRATO\n{antes}\nLEI COMPLEMENTAR Nº 123/2006, E ALTERAÇÕES\n")

    def test_decreto_sem_epigrafe_que_cita_lei_fica_pendente(self):
        ato = atos("REGULAMENTA O INCISO VII DO CAPUT DO ART. 12 DA\n"
                   "LEI Nº 14.133, DE 1º DE ABRIL DE 2021, PARA DISPOR\nDECRETA:\nArt. 1º Texto.")[0]
        self.assertEqual((None, PENDENTE), (ato.norma, ato.erro))

    def test_norma_que_cita_lei_com_ementa_em_minusculas_fica_pendente(self):
        ato = atos("Regulamenta o art. 12 da\nLEI Nº 14.133, DE 1º DE ABRIL DE 2021, PARA DISPOR\n"
                   "DECRETA:\nArt. 1º Texto.")[0]
        self.assertEqual((None, PENDENTE), (ato.norma, ato.erro))

    def test_lei_sancionada_com_epigrafe_nao_reconhecida_fica_pendente(self):
        ato = atos("ALTERA O CAPUT DO ART. 3º DA\nLEI MUNICIPAL Nº 2.100/2015.\n"
                   "LEI ORDINÁRIA MUNICIPAL Nº 2.702/2026\nO PREFEITO sanciona a seguinte Lei:\nArtigo 1º Texto.")[0]
        self.assertEqual((None, PENDENTE), (ato.norma, ato.erro))

    def test_lei_depois_de_travessao_com_artigo_sem_ponto_continua_gravada(self):
        for abertura in ("Art 1º Texto.", "Artigo 1º Texto.", "O Prefeito sanciona a seguinte Lei:"):
            with self.subTest(abertura=abertura):
                self.assertEqual("8", atos(f"GABINETE –\nLEI Nº 8/2026\n{abertura}")[0].norma.numero)

    def test_artigo_de_milhar_abaixo_da_citacao_nao_abre_uma_norma(self):
        self.assert_nao_e_norma("ARRECADAÇÃO DE IMÓVEL ABANDONADO –\nDECRETO MUNICIPAL Nº 029/2025.\n"
                                "a que alude o\nartigo 1.276 do Código Civil.")

    def test_artigo_ou_verbo_no_meio_da_prosa_nao_abre_uma_norma(self):
        for prosa in ("Vigência nos termos do artigo 1º da Lei.", "conforme art. 1º do edital.",
                      "a cláusula que sanciona o atraso", "o que resolve o contrato"):
            with self.subTest(prosa=prosa):
                self.assert_nao_e_norma(EXTRATO_COM_TRAVESSAO + prosa)

    def test_decreta_espacado_sem_epigrafe_fica_pendente(self):
        ato = atos("REGULAMENTA O INCISO VII DO CAPUT DO ART. 12 DA\n"
                   "LEI Nº 14.133, DE 1º DE ABRIL DE 2021, PARA DISPOR\nD E C R E T A:\nArt. 1º Texto.")[0]
        self.assertEqual((None, PENDENTE), (ato.norma, ato.erro))

    def test_lei_descartada_como_citacao_fica_pendente(self):
        for antes in ("GABINETE DO", "Secretaria Municipal de"):
            with self.subTest(antes=antes):
                ato = atos(f"{antes}\n{LEI}")[0]
                self.assertEqual((None, PENDENTE), (ato.norma, ato.erro))

    def test_resolucao_que_so_diz_resolve_e_cita_uma_lei_fica_pendente(self):
        ato = atos("DISPÕE SOBRE O REGIMENTO, NOS TERMOS DA\nLEI Nº 14.133/2021.\n"
                   "A CÂMARA MUNICIPAL RESOLVE:\nArt. 1º Texto.")[0]
        self.assertEqual((None, PENDENTE), (ato.norma, ato.erro))

    def test_portaria_com_artigos_que_cita_lei_nao_fica_pendente(self):
        self.assert_nao_e_norma("PORTARIA Nº 1/2026\nNOMEIA SERVIDOR, NOS TERMOS DA\nLEI Nº 14.133/2021.\n"
                                "O PRESIDENTE DA CÂMARA RESOLVE:\nArt. 1º Texto.")

    def test_portaria_abreviada_com_artigos_nao_fica_pendente(self):
        self.assert_nao_e_norma("PORT. N°368 CONCEDE SUPRIMENTO, NOS TERMOS DA\nLEI MUNICIPAL Nº 1.251/2026\n"
                                "Art. 1º Texto.")

    def test_ato_depois_da_citacao_mantem_o_municipio(self):
        self.assertEqual("PAULISTA", atos(EXTRATO_COM_DA, "SECRETARIA\n" + LEI)[1].norma.municipio)

    def test_lei_depois_de_cabecalho_ou_rotulo_em_caixa_alta_continua_gravada(self):
        for antes in ("SECRETARIA MUNICIPAL DE", "GABINETE DO PREFEITO E", "QUADRA A", "GRUPO O"):
            for titulo in ("LEI Nº 8, DE 1 DE MARÇO DE 2026", "LEI MUNICIPAL Nº 8/2026"):
                with self.subTest(antes=antes, titulo=titulo):
                    self.assert_grava(antes, titulo)

    def test_lei_depois_do_anuncio_da_propria_norma_continua_gravada(self):
        for antes in ("EU SANCIONO A", "A MESA DIRETORA PROMULGA A", "A CÂMARA APROVOU A", "PROMULGO O"):
            with self.subTest(antes=antes):
                self.assert_grava(antes, "LEI Nº 8/2026")

    def test_ementa_terminada_em_travessao_acima_da_lei_continua_gravada(self):
        self.assert_grava("RODOVIÁRIOS -", "LEI N°. 3.174, DE 24 DE ABRIL DE 2026.")
        norma = atos("GABINETE –\nLEI Nº 8/2026\nArt. 1º Texto.")[0].norma
        self.assertEqual("8", norma.numero)

    def test_linha_em_branco_encerra_a_frase(self):
        self.assert_grava("DETERMINAÇÕES DA\n", "LEI Nº 8/2026")


if __name__ == "__main__":
    unittest.main()
