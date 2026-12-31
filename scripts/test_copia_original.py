"""O envio durante a coleta, com um cliente falso: nada sai para a rede."""
import contextlib
import gzip
import hashlib
import io
import json
import tempfile
import sys
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import coletor
import comum
import copia_original
import internet_archive_client as ia
import materializar_textos_articulados_sapl as materializar
import normalizar
import reconverter
sys.path.insert(0, str(copia_original.PASTA_DOS_SCRIPTS / 'estados'))
import rj_constituicao

PDF = b"%PDF-1.4 x"
SHA = hashlib.sha256(PDF).hexdigest()


class Cliente:
    def __init__(self, falha=False):
        self.falha, self.enviados, self.listagens = falha, [], 0

    def listar(self, item):
        self.listagens += 1
        if self.falha:
            raise ia.ErroInternetArchive("fora do ar")
        return set()

    def enviar(self, dados, item, nome, metadados):
        self.enviados.append((item, nome))

    def dono(self, item):
        return "eu@x"

    def conta(self):
        return "eu@x"

    def url_publica(self, item, nome):
        return f"https://archive.org/download/{item}/{nome}"


class Base(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)

    def ligar(self, cliente):
        arquivador = copia_original.Arquivador(cliente)
        remendo = mock.patch.object(copia_original, "_arquivador", arquivador)
        remendo.start()
        self.addCleanup(remendo.stop)
        return arquivador


class Nomes(unittest.TestCase):
    def test_item_por_fonte_e_ano(self):
        self.assertEqual("leis-abertas-sp-leis-ordinarias-1990",
                         copia_original.identificador("SP", "leis-ordinarias", "1990"))
        self.assertEqual("leis-abertas-sp-sao-joao-sem-ano", copia_original.identificador("SP", "São João", None))

    def test_item_longo_e_cortado_sem_colidir(self):
        a, b = (copia_original.identificador("sp", "m" * 120 + fim, 1990) for fim in "ab")

        self.assertEqual((95, 95), (len(a), len(b)))  # sobra espaço para o sufixo da parte
        self.assertNotEqual(a, b)

    def test_nome_tem_a_extensao_do_conteudo_e_o_hash(self):
        self.assertEqual(f"lei-1-{SHA[:8]}.pdf", copia_original.nome_remoto("x/lei-1.html.gz", PDF))


class Campos(Base):
    def test_desligado_nao_grava_campo_nenhum(self):
        self.assertEqual([], copia_original.campos(PDF, "sp", "leis", 1990, "a.pdf"))

    def test_envia_uma_vez_o_mesmo_original(self):
        cliente = Cliente()
        self.ligar(cliente)

        primeiro = copia_original.campos(PDF, "sp", "leis", 1990, "a.pdf")

        self.assertEqual(primeiro, copia_original.campos(PDF, "sp", "leis", 1990, "a.pdf"))
        self.assertEqual((1, 1), (len(cliente.enviados), cliente.listagens))
        self.assertEqual(["arquivo_sha256", "arquivo_bytes", "arquivo_copia"], [chave for chave, _ in primeiro])

    def test_falha_grava_o_hash_registra_e_desiste_depois_de_algumas(self):
        cliente = Cliente(falha=True)
        arquivador = self.ligar(cliente)
        arquivador.falhas = self.pasta / "_falhas.jsonl"

        for ano in range(5):
            campos = copia_original.campos(PDF, "sp", "leis", ano, "a.pdf")

        self.assertEqual([("arquivo_sha256", SHA), ("arquivo_bytes", len(PDF))], campos)
        self.assertEqual(copia_original.FALHAS_SEGUIDAS_PARA_DESISTIR, cliente.listagens)
        linhas = arquivador.falhas.read_text().splitlines()
        self.assertEqual(["sem_copia"] * 5, [json.loads(linha)["status"] for linha in linhas])

    def test_gravar_poe_os_campos_depois_da_fonte(self):
        cliente = Cliente()
        self.ligar(cliente)
        md = self.pasta / "SP" / "leis-ordinarias" / "1990" / "lei-1.md"
        with mock.patch.object(comum, "RAIZ_ESTADUAIS", str(self.pasta)):
            comum.gravar(str(md), str(self.pasta / "f" / "lei-1.html.gz"), PDF,
                         [("titulo", "Lei"), ("fonte", "https://x"), ("revogada", None)], "# Lei\n")

        chaves = [linha.split(":")[0] for linha in md.read_text().split("---")[1].strip().splitlines()]
        self.assertEqual(["titulo", "fonte", "arquivo_sha256", "arquivo_bytes", "arquivo_copia", "revogada",
                          "baixado_em"], chaves)
        self.assertEqual("leis-abertas-sp-leis-ordinarias-1990", cliente.enviados[0][0])


class Pendencias(Base):
    def gravar(self, **extra):
        md = self.pasta / "GO" / "leis-ordinarias" / "1990" / "lei-1.md"
        with mock.patch.object(comum, "RAIZ_ESTADUAIS", str(self.pasta)):
            comum.gravar(str(md), str(self.pasta / "f" / "lei-1.html.gz"), "<p>texto</p>",
                         [("fonte", "https://x")], "# Lei\n", **extra)
        return md.read_text()

    def test_envia_o_arquivo_baixado_e_nao_o_texto_tirado_dele(self):
        cliente = Cliente()
        self.ligar(cliente)

        self.assertIn(f'arquivo_sha256: "{SHA}"', self.gravar(original=PDF))
        self.assertNotIn("arquivo_", self.gravar(original=b""))
        self.assertEqual(1, len(cliente.enviados))

    def test_preservar_so_herda_a_copia_do_mesmo_original(self):
        anterior = f'---\nfonte: "x"\narquivo_sha256: "{SHA}"\narquivo_bytes: 10\narquivo_copia: "https://c"\n---\n'

        self.assertEqual([("arquivo_sha256", SHA), ("arquivo_bytes", len(PDF)), ("arquivo_copia", "https://c")],
                         copia_original.preservar(["---\nfonte: 1\n---\n", anterior], PDF))
        self.assertEqual([], copia_original.preservar([anterior], b"outro"))

    def test_falhas_vao_para_o_destino_do_coletor(self):
        arquivador = self.ligar(Cliente())
        (self.pasta / "federal").mkdir()
        with mock.patch.object(coletor, "RAIZ", self.pasta):
            coletor.registrar_falhas_no_destino(["federal"])

        self.assertEqual(str(self.pasta / "federal" / "_falhas.jsonl"), arquivador.falhas)

    def test_materializador_confere_o_html_antes_de_enviar(self):
        self.ligar(Cliente())
        (self.pasta / "a.html").write_bytes(PDF)
        with mock.patch.object(materializar, "ROOT", self.pasta):
            campos = materializar.campos_do_original({"arquivo": "a.html", "sha256": SHA}, "PB", "Cidade", "leis", 2000)
            with self.assertRaises(ValueError):
                materializar.campos_do_original({"arquivo": "a.html", "sha256": "0"}, "PB", "Cidade", "leis", 2000)

        self.assertEqual(SHA, campos["arquivo_sha256"])

    def test_reconverter_e_normalizar_mantem_os_campos(self):
        campos = 'arquivo_sha256: "a"\narquivo_bytes: 1\narquivo_copia: "https://c"'
        md, fonte = self.pasta / "lei.md", self.pasta / "lei.html.gz"
        md.write_text(f'---\n{campos}\nfonte: "x"\ntipo: "Lei"\n---\n# Lei\n\nantigo\n')
        fonte.write_bytes(gzip.compress(b"<p>Art. 1 novo texto</p>"))

        self.assertTrue(reconverter.reconverter_arquivo(str(md), str(fonte), "GO"))

        self.assertIn(campos, md.read_text())
        normalizado = normalizar.normalizar_cabecalho(md.read_text())
        normalizado = normalizado[0] if isinstance(normalizado, tuple) else normalizado
        self.assertIn('fonte: "x"\n' + campos, normalizado)


class Revisao(Base):
    def test_extensao_de_xml_e_de_documento_zipado(self):
        for dados, extensao in ((b"<?xml version='1.0'?><a/>", ".xml"), (b"<?xml?><html/>", ".html"),
                                (b"PK..word/document.xml", ".docx"), (b"PK..secao com word/ no texto", ".zip"), (b"PK..a.txt", ".zip")):
            self.assertTrue(copia_original.nome_remoto("lei.bin", dados).endswith(extensao), dados)

    def test_norma_sem_ano_nao_repete_o_sufixo(self):
        self.ligar(Cliente())
        with mock.patch.object(comum, "RAIZ_ESTADUAIS", str(self.pasta)):
            campos = comum.campos_da_copia(str(self.pasta / "RS/leis-ordinarias/sem-ano/lei-1.md"), "lei-1.html.gz", PDF)

        self.assertIn("leis-abertas-rs-leis-ordinarias-sem-ano/", dict(campos)["arquivo_copia"])

    def test_so_um_script_de_coleta_publica(self):
        pasta = copia_original.PASTA_DOS_SCRIPTS
        casos = {pasta / "baixar_rfb.py": True, pasta / "estados" / "go.py": True, pasta / "test_rfb.py": False,
                 "/ide/_jb_unittest_runner.py": False, "/x/bin/pytest": False, None: False}
        for arquivo, publica in casos.items():
            principal = mock.Mock(__file__=arquivo and str(arquivo))
            with mock.patch.dict(sys.modules, {"__main__": principal}), contextlib.chdir(pasta):
                self.assertEqual(publica, copia_original._programa_de_coleta(), arquivo)

    def test_constituicao_do_rj_envia_um_zip_com_todas_as_secoes(self):
        cliente = Cliente()
        self.ligar(cliente)
        md = self.pasta / "RJ/constituicao/1989/c.md"
        with mock.patch.object(comum, "RAIZ_ESTADUAIS", str(self.pasta)):
            rj_constituicao.gravar_compilacao(str(md), str(self.pasta / "f/c.html.gz"), [PDF, b"<p>2</p>"],
                                              [("fonte", "https://x")], "# C\n")
        pacote = rj_constituicao.zip_das_secoes([PDF, b"<p>2</p>"])

        [(_, nome)] = cliente.enviados
        self.assertTrue(nome.endswith(".zip"), nome)
        self.assertIn(f'arquivo_sha256: "{hashlib.sha256(pacote).hexdigest()}"', md.read_text())
        with zipfile.ZipFile(io.BytesIO(pacote)) as aberto:
            self.assertEqual([PDF, b"<p>2</p>"], [aberto.read(n) for n in aberto.namelist()])


class Partes(Base):
    def test_nova_execucao_acha_o_arquivo_na_segunda_parte(self):
        arquivo = (copia_original.nome_remoto("a.html", b"3"), "1", hashlib.md5(b"3").hexdigest())
        cliente = Cliente()
        conteudo = {"leis-abertas-rj-leis-1990": {("outro", "1", "x")}, "leis-abertas-rj-leis-1990-p2": {arquivo}}
        cliente.listar = lambda item: set(conteudo.get(item, ()))
        arquivador = self.ligar(cliente)
        with mock.patch.object(copia_original, "ARQUIVOS_POR_ITEM", 1):
            campos = dict(arquivador.campos(b"3", "rj", "leis", 1990, "a.html"))

        self.assertEqual([], cliente.enviados)
        self.assertIn("/leis-abertas-rj-leis-1990-p2/", campos["arquivo_copia"])

    def test_item_cheio_abre_a_parte_seguinte_e_nao_reenvia(self):
        cliente = Cliente()
        arquivador = self.ligar(cliente)
        with mock.patch.object(copia_original, "ARQUIVOS_POR_ITEM", 2):
            links = [dict(arquivador.campos(d, "rj", "leis", 1990, "a.html"))["arquivo_copia"] for d in (b"1", b"2", b"3")]
            repetido = dict(arquivador.campos(b"1", "rj", "leis", 1990, "a.html"))["arquivo_copia"]

        self.assertEqual(["leis-abertas-rj-leis-1990", "leis-abertas-rj-leis-1990", "leis-abertas-rj-leis-1990-p2"],
                         [item for item, _ in cliente.enviados])
        self.assertIn("/leis-abertas-rj-leis-1990-p2/", links[2])
        self.assertEqual(links[0], repetido)


class OutraConta(Base):
    def test_pula_o_item_alheio_sem_contar_como_falha(self):
        cliente = Cliente()
        cliente.listar = lambda item: {("outro", "1", "x")} if item == "leis-abertas-rj-leis-1990" else set()
        cliente.dono = lambda item: "outra@x"
        arquivador = self.ligar(cliente)
        arquivador.falhas = str(self.pasta / "_falhas.jsonl")

        alheios = [dict(arquivador.campos(PDF, "rj", "leis", 1990, "a.html")) for _ in range(4)]
        proprio = dict(arquivador.campos(PDF, "sp", "leis", 1990, "a.html"))

        self.assertTrue(all("arquivo_copia" not in c for c in alheios))
        self.assertIn("arquivo_copia", proprio)
        self.assertEqual(["leis-abertas-sp-leis-1990"], [item for item, _ in cliente.enviados])
        self.assertIn("item de outra conta", (self.pasta / "_falhas.jsonl").read_text())


class Regravacao(unittest.TestCase):
    def rodar(self, ativo, regrava, resposta):
        class Falso(coletor.Coletor):
            def destinos(self, argumentos):
                return []

            def regrava_normas(self, argumentos):
                return regrava

            def coletar(self, argumentos):
                return 0

        with mock.patch.object(copia_original, "ativar", return_value=ativo), \
                mock.patch.object(coletor, "exigir_links"), mock.patch("builtins.input", side_effect=resposta):
            return Falso().rodar()

    def test_so_pede_confirmacao_para_regravar_sem_o_envio(self):
        self.assertEqual(0, self.rodar(True, True, AssertionError("não devia perguntar")))
        self.assertEqual(0, self.rodar(False, False, AssertionError("não devia perguntar")))
        self.assertEqual(0, self.rodar(False, True, ["s"]))
        self.assertEqual(1, self.rodar(False, True, [""]))
        self.assertEqual(1, self.rodar(False, True, EOFError()))


class Ativacao(unittest.TestCase):
    def test_so_o_fluxo_comum_dos_coletores_ativa(self):
        class Falso(coletor.Coletor):
            def destinos(self, argumentos):
                return []

            def coletar(self, argumentos):
                return 0

        with mock.patch.object(copia_original, "ativar") as ativar:
            Falso().rodar()

        ativar.assert_called_once_with()

    @mock.patch.object(copia_original, "_arquivador", None)  # uma falha aqui não liga o envio nos outros
    def test_nunca_liga_durante_os_testes(self):
        with mock.patch.object(ia, "carregar_credenciais") as carregar:
            self.assertFalse(copia_original.ativar())

        carregar.assert_not_called()


if __name__ == "__main__":
    unittest.main()
