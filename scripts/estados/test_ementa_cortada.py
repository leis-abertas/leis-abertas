import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import spl_agape  # noqa: E402
from ementa_cortada import completar, foi_cortada  # noqa: E402

INICIO = "Dá nova redação ao programa estadual e dá outras providê"
INTEIRA = "Dá nova redação ao programa estadual e dá outras providências."


class FoiCortada(unittest.TestCase):
    def test_so_o_tamanho_do_limite_sem_pontuacao_final(self):
        self.assertTrue(foi_cortada("a" * 254))
        self.assertTrue(foi_cortada("a" * 255))
        for inteira in ("a" * 253, "a" * 256, "a" * 254 + ".", "a" * 254 + ")", "a" * 254 + '"'):
            self.assertFalse(foi_cortada(inteira), inteira[-5:])


class Completar(unittest.TestCase):
    def test_vai_do_comeco_da_ementa_ate_o_fim_do_paragrafo(self):
        corpo = f"# Lei\n\nREPUBLICADA. {INTEIRA}\n\n**Art. 1º** Outro."
        self.assertEqual(completar(INICIO, corpo), INTEIRA)

    def test_ignora_maiusculas_espacos_markdown_e_ordinal(self):
        corpo = "*Altera  a Lei n° 1 da\n**ASSOCIAÇÃO** local\\.*"
        self.assertEqual(completar("altera a lei nº 1 da Associação", corpo), "Altera a Lei nº 1 da ASSOCIAÇÃO local.")

    def test_tabela_html_nao_leva_tags_para_a_ementa(self):
        corpo = f"<table><tr><td><p>{INTEIRA}</p>  </td></tr><tr><td>Art. 1</td></tr></table>"
        self.assertEqual(completar(INICIO, corpo), INTEIRA)

    def test_anotacao_do_site_e_descartada(self):
        for anotada in (f"{INICIO} *Lei regulam", f"{INTEIRA} *Lei regulam"):
            self.assertEqual(completar(anotada, INTEIRA), INTEIRA)

    def test_varias_anotacoes_sao_descartadas_e_o_item_com_asterisco_fica(self):
        self.assertEqual(completar(f"{INTEIRA} *Lei promulgada. *Ver Decreto", INTEIRA), INTEIRA)
        self.assertEqual(completar("Cria cargos: * - um de", "Cria cargos: * - um de Psicólogo."),
                         "Cria cargos: - um de Psicólogo.")
        self.assertIsNone(completar("Cria cargos: * - um de Psicólogo", "Cria cargos: um de Médico."))

    def test_ementa_so_com_anotacao_nao_casa_com_qualquer_bloco(self):
        self.assertIsNone(completar("*Dispõe sobre o que o texto não tem", "LEI Nº 1\n\nOutro"))

    def test_ementa_que_ja_esta_inteira_fica_como_o_site_mostra(self):
        self.assertEqual(completar("dispõe sobre X", "Dispõe sobre X"), "dispõe sobre X")

    def test_ignora_pontuacao_e_acentos(self):
        self.assertEqual(completar("Desenvolvimento da Regiao Semi-Arida - banco, e da ou",
                                   "Desenvolvimento da Região Semi Árida – Banco e dá outras providências."),
                         "Desenvolvimento da Região Semi Árida – Banco e dá outras providências.")

    def test_aspas_de_abertura_vao_junto(self):
        self.assertEqual(completar('"Declara de utilidade públi', 'Lei: “Declara de utilidade pública.”'),
                         "“Declara de utilidade pública.”")

    def test_numero_ou_palavra_diferente_nao_completa(self):
        for texto in ("Altera a Lei 7.001 e dá outras.", "Revoga a Lei 7.000 e dá outras."):
            self.assertIsNone(completar("Altera a Lei 7.000 e dá", texto))

    def test_trecho_diferente_nao_completa(self):
        self.assertIsNone(completar(INICIO, "Dá outra redação ao programa."))


class Parecida(unittest.TestCase):
    SITE = "A alenação de ações ordinárias da empresa de energia, pertencentes ao Governo do Estado, obedece à Lei 7.000 e de"
    TEXTO = SITE.replace("alenação", "alienação") + "pende de autorização."

    def test_erro_de_digitacao_e_completado_com_o_texto_da_norma(self):
        corpo = f"# Lei\n\n**Art. 1º** - {self.TEXTO}"
        self.assertEqual(completar(self.SITE, corpo), self.TEXTO)

    def test_erro_na_primeira_palavra_tambem(self):
        self.assertEqual(completar("O " + self.SITE[2:], self.TEXTO), self.TEXTO)

    def test_numero_diferente_nao_completa(self):
        self.assertIsNone(completar(self.SITE, self.TEXTO.replace("7.000", "7.001")))

    def test_separador_de_milhar_nao_conta_como_numero_diferente(self):
        sem_ponto = self.TEXTO.replace("7.000", "7000")
        self.assertEqual(completar(self.SITE, sem_ponto), sem_ponto)

    def test_nao_comeca_no_meio_da_frase(self):
        site = "Elevado o percentual do fundo estadual de apoio aos municípios, na forma que especifica a lei de 1994 e de"
        texto = "Fica e" + site[1:].replace("municípios", "municipíps") + " outras."
        self.assertEqual(completar(site, f"**Art. 1º** - {texto}"), texto)

    def test_abreviatura_nao_e_comeco_de_frase(self):
        site = "Elevado o percentual do fundo estadual de apoio aos municípios, na forma que especifica a lei de 1994 e de"
        texto = "O art. 3º fica e" + site[1:].replace("municípios", "municipíps") + " outras."
        self.assertEqual(completar(site, f"ART. 1º {texto}"), texto)
        self.assertIsNone(completar(site, texto.replace("O art", "o art")))

    def test_bloco_mais_curto_que_a_ementa_nao_completa(self):
        self.assertIsNone(completar(self.SITE + " revoga leis", self.TEXTO[:len(self.SITE)]))

    def test_no_empate_fica_o_primeiro_bloco(self):
        self.assertEqual(completar(self.SITE, f"{self.TEXTO}\n\nArt. 1º {self.TEXTO} Mais."), self.TEXTO)

    def test_numero_seguido_de_pontuacao_nao_e_numero_cortado(self):
        site = self.SITE.replace("e de", "Lei 82,")
        self.assertIsNone(completar(site, site.replace("alenação", "alienação").replace("82,", "821,")))

    def test_nao_aceita_incisos_por_vir_nem_redacao_alterada(self):
        for fim in (" conforme:", " (Redação dada pela Lei 1)"):
            self.assertIsNone(completar(self.SITE, self.TEXTO + fim))

    def test_redacao_diferente_nao_completa(self):
        outro = self.TEXTO.replace("ordinárias da empresa de energia", "preferenciais de outra companhia")
        self.assertIsNone(completar(self.SITE, outro))


class Processar(unittest.TestCase):
    CORTADA = ("Altera a lei do programa estadual " * 8)[:255]

    def processar(self, corpo):
        it = {"tipo": "3", "Numero": "1", "Ano": "2019", "cod": "9", "Ementa": self.CORTADA}
        with mock.patch.object(spl_agape, "ja_gravada", return_value=False), \
                mock.patch.object(spl_agape, "localizar_texto",
                                  return_value=("u", f"<p>{corpo}</p>".encode(), "text/html; charset=utf-8")), \
                mock.patch.object(spl_agape, "gravar") as gravar:
            resultado = spl_agape.processar(it)
        return resultado, dict(gravar.call_args.args[3])["ementa"]

    def test_grava_a_ementa_completada(self):
        inteira = self.CORTADA + " e dá outras providências."
        self.assertEqual(self.processar(inteira), (("ok", None), " ".join(inteira.split())))

    def test_ementa_que_termina_em_ponto_fica_como_o_site_mostra(self):
        no_site = self.CORTADA[:254] + "."
        self.assertEqual(spl_agape.ementa_da_norma(no_site, no_site.upper() + " Mais."),
                         (" ".join(no_site.split()), False))

    def test_sem_o_trecho_no_texto_grava_a_do_site_e_registra(self):
        (status, falha), ementa = self.processar("Texto sem relação alguma com o que o índice mostrou.")
        self.assertEqual((status, falha["cod"], falha["motivo"]), ("ok", "9", "ementa cortada pela fonte"))
        self.assertTrue(falha["url"].endswith("/norma.aspx?id=9"))
        self.assertEqual(ementa, " ".join(self.CORTADA.split()))


if __name__ == "__main__":
    unittest.main()
