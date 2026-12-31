import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import spl_agape  # noqa: E402
from spl_listagem import corrigir_ordinal, ler_listagem  # noqa: E402


def item(cod, numero, ementa, situacao="Revogada"):
    """Trecho como o da listagem real; o site não escapa a ementa dentro do onclick."""
    return f'''<div class="kt-widget5__item d-block">
      <a href="norma.aspx?id={cod}&tipo=3&ano=1985" class="kt-widget5__title">
          Lei Ordin&#225;ria
          n° {numero}/1985
      </a>
      <button type="button" style="display:none" onclick="EscutarTexto('{ementa}')"></button>
      <span>Data:</span> <span class="kt-font-info">13/09/1985</span>
      <span>Situação:</span> <span class="kt-font-info">{situacao}</span>
    </div>'''


def pagina(*itens, total=None):
    total = len(itens) if total is None else total
    return ('<select name="ctl00$ContentPlaceHolder1$ddl_ItensExibidos"></select>'
            f"Localizada(s) <strong>{total}</strong> ato(s)" + "".join(itens))


class LerListagem(unittest.TestCase):
    def test_ementa_com_aspas_e_virgulas_nao_troca_os_campos(self):
        # no CSV, o id desta norma virava ' ES-245."'
        ementa = 'Visa denominar  "Dário Salvador" o trecho da estrada Rancho Fundo-Bananal, ES-245.'
        self.assertEqual(ler_listagem(pagina(item("8643", "3.737", ementa))), [{
            "cod": "8643", "Numero": "3737", "Ano": "1985", "Data": "13/09/1985",
            "Ementa": ementa, "Situação": "Revogada"}])

    def test_ementa_com_apostrofo_quebra_de_linha_e_aspas_no_fim(self):
        for ementa in ("Título ao Senhor Francesco D'Aiuto.", 'Altera a lei.\nEscola "Caboclo Bernardo"'):
            with self.subTest(ementa):
                self.assertEqual(ler_listagem(pagina(item("1", "2", ementa)))[0]["Ementa"], ementa)

    def test_ano_sem_normas_e_uma_lista_vazia(self):
        self.assertEqual(ler_listagem(pagina()), [])

    def test_pagina_de_erro_ou_item_irreconhecivel_nao_passam_calados(self):
        for ruim in ("<html>erro</html>", pagina('<div class="kt-widget5__item">sem link</div>')):
            with self.subTest(ruim[:40]), self.assertRaises(ValueError):
                ler_listagem(ruim)


class CorrigirOrdinal(unittest.TestCase):
    def test_grau_e_anel_depois_de_n_viram_indicador_ordinal(self):
        for antes, depois in (("Lei n° 7.000", "Lei nº 7.000"), ("Lei n˚ 7.000", "Lei nº 7.000"),
                              ("N° 1", "Nº 1"), ("(n.° 2)", "(n.º 2)"), ("Lei nº 3", "Lei nº 3")):
            with self.subTest(antes):
                self.assertEqual(corrigir_ordinal(antes), depois)

    def test_temperatura_angulo_e_n_no_fim_de_palavra_ficam(self):
        for texto in ("a 30° C", "ângulo de 45˚", "Edson° Silva"):
            with self.subTest(texto):
                self.assertEqual(corrigir_ordinal(texto), texto)


class Processar(unittest.TestCase):
    def test_so_a_ementa_gravada_tem_o_ordinal_corrigido(self):
        corpo = "<p>Revoga dispositivo da Lei n° 7.000, que dispõe sobre o imposto estadual.</p>"
        it = {"tipo": "3", "Numero": "1", "Ano": "2019", "cod": "9", "Ementa": "Altera a Lei n˚ 7.000."}
        with mock.patch.object(spl_agape, "ja_gravada", return_value=False), \
                mock.patch.object(spl_agape, "localizar_texto",
                                  return_value=("u", corpo.encode(), "text/html; charset=utf-8")), \
                mock.patch.object(spl_agape, "gravar") as gravar:
            self.assertEqual(spl_agape.processar(it), ("ok", None))
        _, _, _, meta, md = gravar.call_args.args
        self.assertEqual(dict(meta)["ementa"], "Altera a Lei nº 7.000.")
        self.assertIn("n° 7.000", md)


class Listar(unittest.TestCase):
    CHEIA = [item(str(n), str(n), "x") for n in range(100)]

    def listar(self, *paginas):
        respostas = [p.encode() for p in (paginas[0], *paginas)]  # a 1ª é pedida duas vezes
        with mock.patch.object(spl_agape, "abrir", side_effect=respostas):
            return spl_agape.listar("3", "1985")

    def test_junta_as_paginas(self):
        itens = self.listar(pagina(*self.CHEIA, total=101), pagina(item("100", "100", "x"), total=101))
        self.assertEqual([i["cod"] for i in itens], [str(n) for n in range(101)])

    def test_para_quando_a_ultima_pagina_se_repete(self):
        cheia = pagina(*self.CHEIA)
        self.assertEqual(len(self.listar(cheia, cheia)), 100)

    def test_listagem_incompleta_e_erro(self):
        repetida = pagina(*self.CHEIA, total=134)
        with self.assertRaises(ValueError):
            self.listar(repetida, repetida)


class NumeroEArquivo(unittest.TestCase):
    def test_numero_perde_os_zeros_a_esquerda(self):
        self.assertEqual(ler_listagem(pagina(item("1", "01", "x")))[0]["Numero"], "1")

    def test_norma_ja_gravada_e_reconhecida_pelo_id(self):
        with tempfile.TemporaryDirectory() as pasta:
            open(os.path.join(pasta, "del-01-2021-id78094.md"), "w").close()
            novo = os.path.join(pasta, "del-1-2021-id78094.md")
            self.assertTrue(spl_agape.ja_gravada(novo, "78094"))
            self.assertFalse(spl_agape.ja_gravada(novo, "8094"))


if __name__ == "__main__":
    unittest.main()
