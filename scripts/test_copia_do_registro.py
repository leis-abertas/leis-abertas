"""A cópia do PDF no registro das reconciliações; sem rede."""
import contextlib
import hashlib
import io
import json
import re
import unittest
from unittest import mock

import completar_copias_do_registro as completar
import copia_original
import reconciliar_diarios_municipais as reconciliar
import test_atualizar_impressoes_municipais as base
import test_reconciliar_substituicao_municipal as substituicao
from test_copia_original import Cliente

SHA = hashlib.sha256(base.PDF).hexdigest()
MD5 = hashlib.md5(base.PDF).hexdigest()
ITEM = "leis-abertas-pr-diarios-2025"


class Registro(substituicao.Edicao):
    def setUp(self):
        super().setUp()
        self.publicar()
        self.ledger = self.raiz / "municipais/_reparos_colunas.json"

    def ligar(self, cliente):
        remendo = mock.patch.object(copia_original, "_arquivador", copia_original.Arquivador(cliente))
        remendo.start()
        self.addCleanup(remendo.stop)
        return cliente

    def aplicar(self):
        with contextlib.redirect_stderr(io.StringIO()) as avisos:
            codigo, saida, _ = self.rodar("--aplicar")
        self.assertEqual(0, codigo, saida)
        return avisos.getvalue()

    def entrada(self):
        return json.loads(self.ledger.read_text())["reconciliacoes"][-1]

    def citar_copia(self, *cabecalhos):
        texto = self.norma.read_text()
        campos = "".join("\n" + c for c in cabecalhos)
        self.norma.write_text(re.sub(r"(?m)^fonte: .*$", lambda m: m[0] + campos, texto))


class Reconciliacao(Registro):
    def test_envia_o_pdf_e_grava_o_endereco_no_lugar_do_caminho(self):
        cliente = self.ligar(Cliente())
        self.aplicar()
        [(item, nome)] = cliente.enviados
        self.assertEqual((ITEM, f"https://archive.org/download/{ITEM}/{nome}"), (item, self.entrada()["copia_pdf"]))
        self.assertNotIn("pdf", self.entrada())

    def test_copia_citada_no_cabecalho_dispensa_a_rede(self):
        cliente = self.ligar(Cliente(falha=True))
        self.citar_copia(f'arquivo_sha256: "{SHA}"', f"arquivo_bytes: {len(base.PDF)}", 'arquivo_copia: "https://c"')
        self.aplicar()
        self.assertEqual(("https://c", 0), (self.entrada()["copia_pdf"], cliente.listagens))

    def test_sem_envio_ou_com_falha_aplica_e_avisa(self):
        for cliente in (None, Cliente(falha=True)):
            with self.subTest(cliente=cliente):
                if cliente:
                    self.ligar(cliente)
                self.assertIn("sem cópia do PDF", self.aplicar())
                self.assertIsNone(self.entrada()["copia_pdf"])

    def test_edicao_sem_ato_gravavel_usa_a_uf_de_qualquer_ato(self):
        ato = mock.Mock(uf="PR", norma=False, cobertura=None)
        cliente = self.ligar(Cliente())
        url = reconciliar.copia_da_edicao(self.pdf, [], [ato], reconciliar.dt.date(2025, 6, 1))
        self.assertIn(ITEM, url)
        self.assertEqual(1, len(cliente.enviados))

    def test_sem_aplicar_nada_e_enviado(self):
        cliente = self.ligar(Cliente())
        self.rodar()
        self.assertEqual(([], 0), (cliente.enviados, cliente.listagens))


class Manifesto(Registro):
    def test_nao_guarda_o_caminho_da_maquina(self):
        self.aplicar()
        texto = (self.raiz / self.entrada()["manifesto"]).read_text()
        self.assertNotIn(str(self.raiz), texto)
        self.assertEqual("edicao.pdf", json.loads(texto)["pdf"])

    def test_fora_da_raiz_fica_relativo_ao_manifesto_ou_so_o_nome(self):
        manifesto = self.raiz / "fora/manifesto.json"
        dados = {"a": [str(manifesto.parent / "x/n.md"), "/outra/pasta/e.pdf"], "b": 1, "c": "texto"}
        self.assertEqual({"a": ["x/n.md", "e.pdf"], "b": 1, "c": "texto"},
                         reconciliar.sem_caminhos_locais(dados, self.raiz / "raiz", manifesto))


class Completar(Registro):
    def setUp(self):
        super().setUp()
        self.aplicar()  # sem envio: a entrada fica sem cópia
        self.antes = self.entrada()
        self.manifesto = json.loads((self.raiz / self.antes["manifesto"]).read_text())

    def completar(self):
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            return completar.completar(self.raiz)

    def test_preenche_sem_mudar_os_outros_campos_e_nao_repete(self):
        cliente = self.ligar(Cliente())
        self.assertEqual(0, self.completar())
        depois = self.entrada()
        self.assertEqual({**self.antes, "copia_pdf": depois["copia_pdf"]}, depois)
        self.assertIn(ITEM, depois["copia_pdf"])
        self.assertEqual(0, self.completar())
        self.assertEqual(1, len(cliente.enviados))

    def test_sem_norma_nos_destinos_usa_a_uf_do_manifesto(self):
        registro = json.loads(self.ledger.read_text())
        registro["reconciliacoes"][-1]["destinos"] = []
        self.ledger.write_text(json.dumps(registro))
        self.ligar(Cliente())
        self.assertEqual(0, self.completar())
        self.assertIn(ITEM, self.entrada()["copia_pdf"])

    def test_pdf_diferente_nao_e_enviado(self):
        cliente = self.ligar(Cliente())
        self.pdf.write_bytes(b"%PDF outro")
        self.assertEqual(1, self.completar())
        self.assertEqual([], cliente.enviados)

    def test_falha_mantem_a_entrada(self):
        self.ligar(Cliente(falha=True))
        self.assertEqual(1, self.completar())
        self.assertEqual(self.antes, self.entrada())


class NoItem(unittest.TestCase):
    def campos(self, conteudo):
        cliente = Cliente()
        cliente.listar = lambda item: set(conteudo.get(item, ()))
        cliente.dono = lambda item: "outra@x"
        arquivador = copia_original.Arquivador(cliente)
        url = dict(arquivador.campos(base.PDF, "pr", "diarios", 2025, "a.pdf"))["arquivo_copia"]
        self.assertEqual([], cliente.enviados)
        return url

    def test_mesmo_conteudo_com_outro_nome_nao_e_reenviado(self):
        igual = (str(len(base.PDF)), MD5)
        for item in (ITEM, ITEM + "-p2"):
            with self.subTest(item=item):
                conteudo = {ITEM: {("x", "1", "y")}, ITEM + "-p2": set()}
                conteudo[item] = conteudo[item] | {("z.pdf", *igual), ("b.pdf", *igual)}
                self.assertTrue(self.campos(conteudo).endswith(f"/{item}/b.pdf"))


if __name__ == "__main__":
    unittest.main()
