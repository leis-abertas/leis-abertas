"""O ano e a data de normas cuja epígrafe não os traz por inteiro (#54)."""
import datetime as dt
import unittest

from classificador_municipal import DATA_DIVERGE, SEM_ANO, SEM_MUNICIPIO, classificar

MUNICIPIOS = {"RO": {"seringueiras": "SERINGUEIRAS", "ouro preto do oeste": "OURO PRETO DO OESTE"}}
CABECALHO = "ESTADO DE RONDÔNIA\nPREFEITURA MUNICIPAL DE SERINGUEIRAS\n\n"
RECHEIO = "Art. 1º " + "Texto do artigo. " * 20 + "\n"
ASSINATURA = "Edifício da Prefeitura, Estado do RO, em 15 de outubro de\n2026.\n"
REPETIDA = "Decreto n° 210/2026 de 15/10/2026"
LEI = "LEI Nº 3.375 DE 23 DE FEVEIRO DE 2026."


def classificado(epigrafe, topo="", fim=ASSINATURA, cabecalho=CABECALHO):
    texto = f"{cabecalho}{epigrafe}\n{topo}{RECHEIO}{fim}Código Identificador:AAAA1111\n"
    return next(classificar(texto, MUNICIPIOS, dt.date(2026, 10, 16)))


class DataNaLinhaDeBaixo(unittest.TestCase):
    def test_data_sozinha_abaixo_do_numero(self):
        for topo in ("15 DE OUTUBRO DE 2026\n", "\n15 DE OUTUBRO DE 2026\n"):
            ato = classificado("DECRETO Nº. 20.387", topo, cabecalho=CABECALHO.replace("SERINGUEIRAS", "OURO PRETO DO OESTE"))
            self.assertEqual("OURO PRETO DO OESTE", ato.norma.municipio)
            self.assertEqual(("20387", "2026-10-15", "2026", "DECRETO Nº. 20.387"),
                             (ato.norma.numero, ato.norma.data, ato.norma.ano, ato.titulo))

    def test_frase_com_data_abaixo_nao_data_o_ato(self):
        ato = classificado("DECRETO Nº. 20.387", "Considerando o edital de 15 de outubro de 2026,\n")
        self.assertEqual(SEM_ANO, ato.erro)


class AnoNoSufixo(unittest.TestCase):
    def test_ano_vem_do_sufixo_e_a_data_fica_vazia(self):
        ato = classificado("DECRETO N 210-2026", f"ESTADO DO: RO\n{REPETIDA}\n")
        self.assertEqual(("210", "", "2026"), (ato.norma.numero, ato.norma.data, ato.norma.ano))

    def test_texto_que_diverge_do_sufixo_e_falha(self):
        casos = {
            "data do título repetido": dict(topo="Decreto n° 210/2026 de 15/10/2025\n"),
            "ano do título repetido": dict(topo="Decreto n° 210/2025\n"),
            "linha de baixo": dict(topo="15 DE OUTUBRO DE 2025\n"),
            "assinatura": dict(fim="Seringueiras, 15 de outubro de 2025.\n"),
            "assinatura posterior à publicação": dict(fim="Seringueiras, 15 de outubro de 2027.\n"),
        }
        for caso, partes in casos.items():
            with self.subTest(caso):
                self.assertEqual(DATA_DIVERGE, classificado("DECRETO N 210-2026", **partes).erro)

    def test_citacao_no_corpo_nao_e_titulo_repetido(self):
        ato = classificado("DECRETO N 210-2026", "Art. 1º Revoga o\nDecreto n° 210/2025 de 03/02/2025\n")
        self.assertEqual("2026", ato.norma.ano)

    def test_sufixo_posterior_a_publicacao_nao_e_ano(self):
        self.assertEqual(SEM_ANO, classificado("DECRETO N 210-2030").erro)


class FimDoTopo(unittest.TestCase):
    def test_titulo_repetido_depois_do_topo_nao_data_o_ato(self):
        ato = classificado("DECRETO Nº 5/2026", "Art. 1º Texto.\nDECRETO Nº 5/2026, DE 15 DE OUTUBRO DE 2026\n")
        self.assertEqual(("", "2026"), (ato.norma.data, ato.norma.ano))

    def test_preambulo_com_varios_espacos_encerra_o_topo(self):
        ato = classificado("DECRETO N 210-2026", "O     Prefeito     Municipal, considerando o\nDecreto n° 210/2025\n")
        self.assertEqual("2026", ato.norma.ano)


class MesIlegivel(unittest.TestCase):
    def test_data_vem_da_assinatura_e_o_texto_fica_como_na_fonte(self):
        ato = classificado(LEI, fim="Câmara Municipal, 23 de fevereiro de 2026.\n")
        self.assertEqual(("2026-02-23", "2026"), (ato.norma.data, ato.norma.ano))
        self.assertIn("FEVEIRO", ato.norma.corpo)

    def test_assinatura_que_diverge_e_falha(self):
        casos = [(LEI, "24 de fevereiro de 2026"), (LEI, "23 de fevereiro de 2025"),
                 ("LEI Nº 10/2026 DE 23 DE FEVEIRO DE 2026", "23 de fevereiro de 2027"),
                 (LEI, "23 de novembro de 2026")]  # posterior à publicação
        for epigrafe, assinada in casos:
            with self.subTest(assinada):
                self.assertEqual(DATA_DIVERGE, classificado(epigrafe, fim=f"Câmara Municipal, {assinada}.\n").erro)

    def test_sem_assinatura_continua_sem_ano(self):
        self.assertEqual(SEM_ANO, classificado(LEI, fim="Presidente\n").erro)


class NadaEDeduzido(unittest.TestCase):
    def test_sem_municipio(self):
        self.assertEqual(SEM_MUNICIPIO, classificado("DECRETO N 210-2026", cabecalho="").erro)

    def test_sem_ano(self):
        self.assertEqual(SEM_ANO, classificado("DECRETO N 210").erro)


if __name__ == "__main__":
    unittest.main()
