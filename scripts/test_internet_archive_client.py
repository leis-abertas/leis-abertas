"""O cliente ias3, sem rede: passa pelo urllib e pelo ritmo de verdade, só o transporte é falso."""
import email.message
import hashlib
import io
import json
import tempfile
import unittest
import urllib.error
import urllib.request
import urllib.response
from pathlib import Path
from unittest import mock

import internet_archive_client as ia
import ritmo

CREDENCIAIS = ia.Credenciais("chave-acesso", "chave-secreta")
DADOS = b"%PDF-1.4 original"


class Servidor(urllib.request.BaseHandler):
    """Devolve as respostas na ordem: (status, cabeçalhos, corpo) ou uma exceção."""

    handler_order = 100  # responde antes do transporte real

    def __init__(self, *respostas):
        self.respostas = list(respostas)
        self.pedidos = []

    def https_open(self, req):
        self.pedidos.append(req)
        resposta = self.respostas.pop(0)
        if isinstance(resposta, Exception):
            raise resposta
        status, cabecalhos, corpo = resposta
        mensagem = email.message.Message()
        for nome, valor in cabecalhos.items():
            mensagem[nome] = valor
        r = urllib.response.addinfourl(io.BytesIO(corpo), mensagem, req.full_url, status)
        r.msg = "simulada"
        return r


OK = (200, {}, b"")


def redirecionar(destino):
    return 307, {"Location": destino}, b""


class Base(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        for alvo, valor in (("ESTADO", str(Path(pasta.name) / "ritmo.json")), ("esperar", lambda url: None),
                            ("adiar", lambda url, segundos: None)):
            remendo = mock.patch.object(ritmo, alvo, valor)
            remendo.start()
            self.addCleanup(remendo.stop)
        self.esperas = []

    def cliente(self, *respostas):
        self.servidor = Servidor(*respostas)
        abrir = ritmo.criar_opener(self.servidor).open
        return ia.InternetArchiveClient(CREDENCIAIS, abrir=abrir, dormir=self.esperas.append)

    def enviar(self, *respostas, **extra):
        return self.cliente(*respostas).enviar(DADOS, "leis-sp-1990", "lei 1ção.pdf", **extra)


class Envio(Base):
    def test_envia_e_devolve_o_que_o_cabecalho_da_norma_precisa(self):
        copia = self.enviar(OK)

        url = "leis-sp-1990/lei%201%C3%A7%C3%A3o.pdf"
        self.assertEqual(ia.Copia("https://archive.org/download/" + url, hashlib.sha256(DADOS).hexdigest(),
                                  len(DADOS)), copia)
        pedido = self.servidor.pedidos[0]
        self.assertEqual(("PUT", "https://s3.us.archive.org/" + url, DADOS),
                         (pedido.get_method(), pedido.full_url, pedido.data))
        self.assertEqual("LOW chave-acesso:chave-secreta", pedido.get_header("Authorization"))
        self.assertEqual(hashlib.md5(DADOS).hexdigest(), pedido.get_header("Content-md5"))
        self.assertEqual("application/pdf", pedido.get_header("Content-type"))
        self.assertEqual("1", pedido.get_header("X-archive-auto-make-bucket"))
        self.assertEqual("0", pedido.get_header("X-archive-queue-derive"))
        self.assertEqual("1", pedido.get_header("X-archive-keep-old-version"))

    def test_metadados_viram_cabecalhos(self):
        self.enviar(OK, metadados={"title": "Leis de São Paulo", "external_id": "x", "subject": ["lei", "sp"]})

        pedido = self.servidor.pedidos[0]
        self.assertEqual("uri(Leis%20de%20S%C3%A3o%20Paulo)", pedido.get_header("X-archive-meta-title"))
        self.assertEqual("x", pedido.get_header("X-archive-meta-external--id"))
        self.assertEqual("lei", pedido.get_header("X-archive-meta01-subject"))
        self.assertEqual("sp", pedido.get_header("X-archive-meta02-subject"))

    def test_307_repete_corpo_e_credencial_dentro_do_archive_org(self):
        self.enviar(redirecionar("https://ia600.s3.us.archive.org/leis-sp-1990/x"), OK)

        segundo = self.servidor.pedidos[1]
        self.assertEqual(("ia600.s3.us.archive.org", DADOS), (segundo.host, segundo.data))
        self.assertEqual("LOW chave-acesso:chave-secreta", segundo.get_header("Authorization"))

    def test_307_para_fora_ou_sem_https_nao_leva_a_credencial(self):
        for destino in ("https://exemplo.com/x", "http://ia600.s3.us.archive.org/x", "https://archive.org.mal.com/x"):
            with self.subTest(destino), self.assertRaises(ia.ErroInternetArchive):
                self.enviar(redirecionar(destino))
            self.assertEqual(1, len(self.servidor.pedidos))

    def test_307_em_laco_desiste(self):
        with self.assertRaisesRegex(ia.ErroInternetArchive, "redirecionamentos"):
            self.enviar(*[redirecionar("https://s3.us.archive.org/x")] * (ia.MAX_REDIRECIONAMENTOS + 1))

    def test_falha_temporaria_e_repetida(self):
        for falha in ((503, {}, b""), (429, {}, b""), (500, {}, b""), urllib.error.URLError("caiu")):
            with self.subTest(falha=falha):
                self.enviar(falha, OK)
                self.assertEqual(2, len(self.servidor.pedidos))

    def test_corpo_do_erro_que_cai_nao_impede_nova_tentativa(self):
        class CorpoQueCai(io.BytesIO):
            def read(self, *args):
                raise TimeoutError("caiu")

        erro = urllib.error.HTTPError("https://s3.us.archive.org/x", 503, "simulada", {}, CorpoQueCai())

        self.enviar(erro, OK)

        self.assertEqual(2, len(self.servidor.pedidos))

    def test_desiste_depois_das_tentativas(self):
        with self.assertRaisesRegex(ia.ErroInternetArchive, "HTTP 503"):
            self.enviar(*[(503, {}, b"")] * ia.TENTATIVAS)
        self.assertEqual(ia.TENTATIVAS - 1, len(self.esperas))

    def test_recusa_nao_e_repetida_e_mostra_o_codigo_sem_as_chaves(self):
        with self.assertRaises(ia.ErroInternetArchive) as erro:
            self.enviar((403, {}, b"<Error><Code>AccessDenied</Code><x>chave-secreta</x></Error>"))
        self.assertEqual(1, len(self.servidor.pedidos))
        self.assertIn("AccessDenied", str(erro.exception))
        self.assertNotIn("chave-secreta", str(erro.exception))

    def test_entrada_invalida_nao_chega_a_rede(self):
        cliente = self.cliente()
        for dados, item, nome, metadados in (
                (b"", "item", "a.pdf", None), (DADOS, "a/b", "a.pdf", None), (DADOS, "item", "../a.pdf", None),
                (DADOS, "item", "/a.pdf", None), (DADOS, "item", "", None), (DADOS, "item", "a.pdf", {"a b": "x"})):
            with self.subTest(item=item, nome=nome), self.assertRaises(ValueError):
                cliente.enviar(dados, item, nome, metadados)
        self.assertEqual([], self.servidor.pedidos)


class Conferencia(Base):
    def conferir(self, resposta):
        corpo = json.dumps(resposta).encode()
        return self.cliente((200, {}, corpo)).conferir(DADOS, "item", "a.pdf")

    def test_copia_igual_diferente_ou_ausente(self):
        arquivo = {"name": "a.pdf", "size": str(len(DADOS)), "md5": hashlib.md5(DADOS).hexdigest()}
        self.assertTrue(self.conferir({"files": [arquivo]}))
        self.assertEqual("https://archive.org/metadata/item", self.servidor.pedidos[0].full_url)
        self.assertIsNone(self.servidor.pedidos[0].get_header("Authorization"))
        self.assertFalse(self.conferir({"files": [{**arquivo, "md5": "0" * 32}]}))
        self.assertFalse(self.conferir({"files": [{**arquivo, "name": "b.pdf"}]}))
        self.assertFalse(self.conferir({}))

    def test_falha_nao_vira_false(self):
        for resposta in ((403, {}, b""), (200, {}, b"<html>"), (200, {}, b"[]"), (200, {}, b"null"), (200, {}, b'{"files": null}'), (200, {}, b'{"files": [null]}')):
            with self.subTest(resposta=resposta), self.assertRaises(ia.ErroInternetArchive):
                self.cliente(resposta).conferir(DADOS, "item", "a.pdf")


class Conta(Base):
    def test_dono_do_item_e_conta_das_chaves(self):
        item = json.dumps({"metadata": {"uploader": "outra@x"}}).encode()
        cliente = self.cliente((200, {}, item), (200, {}, b"{}"), (200, {}, b'{"username": "eu@x"}'), (200, {}, b"{}"))

        self.assertEqual(("outra@x", None, "eu@x"), (cliente.dono("item"), cliente.dono("novo"), cliente.conta()))
        with self.assertRaises(ia.ErroInternetArchive):  # chaves recusadas: sem usuário
            cliente.conta()


class CarregarCredenciais(unittest.TestCase):
    def arquivo(self, texto):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        caminho = Path(pasta.name) / ".env"
        caminho.write_bytes(texto.encode())
        return caminho

    def test_le_o_env_com_aspas_comentario_export_e_crlf(self):
        caminho = self.arquivo(f'# chaves\r\nexport {ia.VARIAVEL_ACESSO}="abc"\r\n{ia.VARIAVEL_SEGREDO}=def\r\n')

        self.assertEqual(ia.Credenciais("abc", "def"), ia.carregar_credenciais({}, [caminho]))

    def test_ambiente_vence_o_arquivo(self):
        caminho = self.arquivo(f"{ia.VARIAVEL_ACESSO}=a\n{ia.VARIAVEL_SEGREDO}=b\n")

        ambiente = {ia.VARIAVEL_ACESSO: "c\n", ia.VARIAVEL_SEGREDO: ""}  # vazia não anula o arquivo

        credenciais = ia.carregar_credenciais(ambiente, [Path("/nao/existe"), caminho])

        self.assertEqual(ia.Credenciais("c", "b"), credenciais)

    def test_chave_vazia_num_env_nao_anula_o_outro(self):
        primeiro = self.arquivo(f"{ia.VARIAVEL_ACESSO}=\n")
        segundo = self.arquivo(f"{ia.VARIAVEL_ACESSO}=a\n{ia.VARIAVEL_SEGREDO}=b\n")

        self.assertEqual(ia.Credenciais("a", "b"), ia.carregar_credenciais({}, [primeiro, segundo]))

    def test_falta_ou_valor_invalido_cita_a_variavel_e_nao_o_valor(self):
        for ambiente in ({}, {ia.VARIAVEL_ACESSO: "a", ia.VARIAVEL_SEGREDO: "se gredo"}):
            with self.subTest(ambiente=ambiente), self.assertRaises(ia.ErroInternetArchive) as erro:
                ia.carregar_credenciais(ambiente, [])
            self.assertIn("INTERNET_ARCHIVE_S3_", str(erro.exception))
            self.assertNotIn("se gredo", str(erro.exception))

    def test_repr_nao_mostra_o_segredo(self):
        self.assertNotIn("chave-secreta", repr(CREDENCIAIS))


if __name__ == "__main__":
    unittest.main()
