"""O registro por edição e a passada nas edições publicadas; sem rede."""
import contextlib
import hashlib
import io
import shutil
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import passada_edicoes_municipais as passada
import registro_edicoes as registro
from test_atualizar_impressoes_municipais import DATA, EDICAO, FONTE, IBGE, PDF, PENDENTE, extracao
from classificador_municipal import cadastro_por_uf
from test_classificador_municipal_resultado import LEI, PREFEITURA, ato, coletar, reconciliar_texto

SHA_PDF = hashlib.sha256(PDF).hexdigest()


class Passada(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name).resolve()
        self.municipais = self.raiz / "municipais"
        indice = self.municipais / "_indice/ibge-municipios.json"
        indice.parent.mkdir(parents=True)
        indice.write_text(passada.municipal.json.dumps(IBGE))
        self.pdf = passada.caminho_do_pdf(self.raiz, FONTE)
        self.pdf.parent.mkdir(parents=True)
        self.pdf.write_bytes(PDF)
        self.norma = self.publicar()

    def publicar(self):
        with extracao(EDICAO, "antigo"):
            dados, manifesto = passada.impressoes.reconciliar.preparar(
                self.pdf, FONTE, DATA, self.raiz, self.raiz / "saida")
        [acao] = dados["acoes"]
        norma = self.raiz / acao["destino"]
        norma.parent.mkdir(parents=True)
        shutil.copyfile(manifesto.parent / acao["destino"], norma)
        return norma

    def percorrer(self, texto=EDICAO, sha_extrator="antigo", shas=(SHA_PDF,), fontes=(FONTE,)):
        edicoes = {fonte: passada.Edicao(DATA, set(shas)) for fonte in fontes}
        with extracao(texto, sha_extrator), contextlib.redirect_stdout(io.StringIO()):
            passada.percorrer(self.raiz, edicoes, cadastro_por_uf(IBGE))
        return registro.carregar(self.municipais)[FONTE]

    def test_acha_a_edicao_pelas_normas_publicadas(self):
        self.assertEqual({FONTE: passada.Edicao(DATA, {SHA_PDF})}, passada.publicadas(self.municipais))

    def test_edicao_sem_erro_e_sem_mudanca(self):
        linha = self.percorrer()

        self.assertEqual((registro.JA_ATUAL, 1, []), (linha["situacao"], linha["atos"], linha["falhas"]))

    def test_erro_entra_com_o_motivo_e_some_depois_de_reprocessada(self):
        com_erro = self.percorrer(EDICAO + PENDENTE)
        with mock.patch.object(passada, "MARCA", "outra"):
            sem_erro = self.percorrer()

        self.assertEqual([{"codigo": "BBB222", "erro": "cabeçalho normativo não reconhecido, código BBB222: "
                                                       "LEI Nº 8 citada,"}], com_erro["falhas"])
        self.assertEqual([], sem_erro["falhas"])

    def test_retomada_nao_repete_o_que_ja_leu(self):
        self.percorrer()

        self.assertEqual(1, self.percorrer(EDICAO + PENDENTE)["atos"])

    def test_linha_so_do_coletor_nao_conta_como_lida(self):
        registro.registrar(self.municipais, registro.linha_da_edicao(FONTE, DATA, registro.JA_ATUAL, []))

        self.assertEqual(1, self.percorrer()["atos"])

    def test_nao_lida_mantem_o_que_se_sabia_e_e_tentada_de_novo(self):
        self.percorrer()
        self.pdf.unlink()
        with mock.patch.object(passada, "MARCA", "outra"), \
                mock.patch.object(passada, "baixar", side_effect=RuntimeError("fora do ar")):
            falha = self.percorrer()

        self.assertEqual((registro.NAO_LIDA, "fora do ar", 1), (falha["situacao"], falha["motivo"], falha["atos"]))
        self.assertNotIn("passada", falha)

    def test_so_impressoes_e_o_segundo_passo(self):
        antes = self.norma.read_bytes()
        linha = self.percorrer(sha_extrator="novo")
        self.assertEqual((registro.SO_IMPRESSOES, antes), (linha["situacao"], self.norma.read_bytes()))

        with extracao(EDICAO, "novo"), contextlib.redirect_stdout(io.StringIO()):
            passada.atualizar_impressoes(self.raiz)

        self.assertEqual(registro.JA_ATUAL, registro.carregar(self.municipais)[FONTE]["situacao"])
        self.assertIn(b'sha256_extrator: "novo"', self.norma.read_bytes())

    def test_conteudo_diferente_precisa_de_reconciliacao(self):
        linha = self.percorrer(EDICAO.replace("Art. 1º Texto.", "Art. 1º Outro."))

        self.assertEqual(registro.RECONCILIACAO, linha["situacao"])

    def test_pdf_diferente_nao_registra_os_atos(self):
        linha = self.percorrer(shas=("outro",))

        self.assertEqual(registro.PDF_DIFERENTE, linha["situacao"])
        self.assertNotIn("atos", linha)

    def test_norma_sem_sha_do_pdf_precisa_de_reconciliacao(self):
        linha = self.percorrer(shas=(None,))

        self.assertEqual((registro.RECONCILIACAO, 1), (linha["situacao"], linha["atos"]))

    def test_duas_edicoes_seguidas_ficam_no_mesmo_registro(self):
        outra = "https://exemplo/e"
        shutil.copyfile(self.pdf, passada.caminho_do_pdf(self.raiz, outra))
        self.percorrer(shas=(None,), fontes=(FONTE, outra))

        self.assertEqual([FONTE, outra], list(registro.carregar(self.municipais)))

    def test_recusa_de_acesso_para_sem_gravar_a_linha(self):
        self.pdf.unlink()
        recusa = urllib.error.HTTPError(FONTE, 403, "Forbidden", {}, None)
        with mock.patch.object(passada.urllib.request, "urlopen", side_effect=recusa), \
                mock.patch.object(passada.ritmo, "_falhas", None), \
                contextlib.redirect_stderr(io.StringIO()), self.assertRaises(passada.ritmo.AcessoNaoPermitido):
            self.percorrer()

        self.assertEqual({}, registro.carregar(self.municipais))


class Gravadores(unittest.TestCase):
    """O coletor e a reconciliação também atualizam a linha."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name).resolve()

    def test_coletor_registra_a_edicao_com_o_ato_em_erro(self):
        coletar(self.pasta, ato("D1", PREFEITURA + LEI.format(n=1)) + ato("D2", "\nLEI Nº 8 citada,\n"))
        [linha] = registro.carregar(self.pasta).values()

        self.assertEqual((registro.JA_ATUAL, 2, ["D2"]),
                         (linha["situacao"], linha["atos"], [f["codigo"] for f in linha["falhas"]]))

    def test_reconciliacao_sem_aplicar_nao_registra(self):
        reconciliar_texto(self.pasta, ato("C1", PREFEITURA + LEI.format(n=1)))

        self.assertEqual({}, registro.carregar(self.pasta / "municipais"))


if __name__ == "__main__":
    unittest.main()
