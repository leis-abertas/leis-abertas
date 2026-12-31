"""A atualização das impressões só toca a norma regenerada igual à publicada; sem rede."""
import contextlib
import hashlib
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import atualizar_impressoes_municipais as atualizar
import baixar_municipal as municipal
from classificador_municipal import CLASSIFICADOR_SHA

IBGE = [{"nome": "Lapa", "regiao-imediata": {"regiao-intermediaria": {"UF": {"sigla": "PR"}}}}]
FONTE, DATA, PDF = "https://exemplo/d", "2025-06-01", b"%PDF"
EDICAO = ("ESTADO DO PARANÁ\nPREFEITURA MUNICIPAL DA LAPA\n\n"
          "LEI Nº 1, DE 1 DE MARÇO DE 2025\nArt. 1º Texto.\nCódigo Identificador:AAA111\n")
PENDENTE = "Art. 1º Texto.\nLEI Nº 8 citada,\nCódigo Identificador:BBB222\n"


def extrator(texto, sha_extrator):
    def extrair_texto(pdf):
        municipal.EXTRACAO_ATUAL = {"sha256_pdf": hashlib.sha256(PDF).hexdigest(),
                                    "sha256_extrator": sha_extrator, "sha256_texto": "texto"}
        return texto
    return extrair_texto


@contextlib.contextmanager
def extracao(texto, sha_extrator="novo"):
    with mock.patch.object(municipal, "texto_do_pdf", extrator(texto, sha_extrator)), \
            mock.patch.multiple(municipal, RAIZ=municipal.RAIZ, EXTRACAO_ATUAL={}, MUNICIPIOS={}):
        yield


class Atualizacao(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name).resolve()
        indice = self.raiz / "municipais/_indice/ibge-municipios.json"
        indice.parent.mkdir(parents=True)
        indice.write_text(json.dumps(IBGE))
        self.pdf = self.raiz / "edicao.pdf"
        self.pdf.write_bytes(PDF)
        self.norma = self.publicar()

    def publicar(self):
        """Grava a norma como o coletor gravaria, com impressões e data de coleta antigas."""
        with extracao(EDICAO, "antigo"):
            dados, manifesto = atualizar.reconciliar.preparar(self.pdf, FONTE, DATA, self.raiz, self.raiz / "saida")
        [acao] = dados["acoes"]
        norma = self.raiz / acao["destino"]
        norma.parent.mkdir(parents=True)
        shutil.copyfile(manifesto.parent / acao["destino"], norma)
        texto = norma.read_text().replace(CLASSIFICADOR_SHA, "velho")
        norma.write_text(re.sub(r"(?m)^baixado_em: .*$", "baixado_em: 2020-01-01", texto))
        return norma

    def editar(self, antigo, novo):
        texto = self.norma.read_text()
        self.assertIn(antigo, texto)
        self.norma.write_text(texto.replace(antigo, novo))

    def rodar(self, *extras, texto=EDICAO):
        argumentos = ["x", "--pdf", str(self.pdf), "--fonte", FONTE, "--data", DATA,
                      "--raiz", str(self.raiz), *extras]
        saida = io.StringIO()
        with extracao(texto), mock.patch.object(sys, "argv", argumentos), \
                contextlib.redirect_stdout(saida), contextlib.redirect_stderr(saida):
            try:
                codigo = atualizar.main()
            except SystemExit as erro:
                codigo = erro.code
        return codigo, saida.getvalue()

    def arquivos(self):
        return {str(p.relative_to(self.raiz)): p.read_bytes()
                for p in self.raiz.glob("municipais/PR/**/*") if p.is_file()}

    def assert_intocada(self, situacao, *extras):
        antes = self.arquivos()
        codigo, saida = self.rodar("--aplicar", *extras)
        self.assertEqual(1, codigo, saida)
        self.assertIn(situacao, saida)
        self.assertEqual(antes, self.arquivos())
        return saida

    def test_norma_igual_muda_so_as_duas_impressoes(self):
        antes = self.norma.read_bytes()
        codigo, saida = self.rodar("--aplicar")
        self.assertEqual(0, codigo, saida)
        esperado = antes.replace(b'"velho"', f'"{CLASSIFICADOR_SHA}"'.encode()).replace(b'"antigo"', b'"novo"')
        self.assertEqual(esperado, self.norma.read_bytes())
        self.assertIn(b"baixado_em: 2020-01-01", esperado)
        self.assertIn("normas gravadas: 1", saida)

    def test_sem_aplicar_nao_grava(self):
        antes = self.arquivos()
        codigo, saida = self.rodar()
        self.assertEqual(0, codigo, saida)
        self.assertIn("1 a atualizar", saida)
        self.assertEqual(antes, self.arquivos())

    def test_norma_atual_nao_muda(self):
        self.rodar("--aplicar")
        saida = self.rodar("--aplicar")[1]
        self.assertIn("1 já atual", saida)
        self.assertIn("normas gravadas: 0", saida)

    def test_data_diferente(self):
        self.editar("data: 2025-03-01", "data: 2025-03-02")
        saida = self.assert_intocada(atualizar.DIFERE)
        self.assertIn("-data: 2025-03-02", saida)
        self.assertIn(self.norma.name, saida)

    def test_diferenca_so_na_quebra_de_linha(self):
        self.norma.write_bytes(self.norma.read_bytes().rstrip(b"\n"))
        self.assertIn("quebras de linha", self.assert_intocada(atualizar.DIFERE))

    def test_publicada_nao_gerada_mostra_o_motivo(self):
        antes = self.arquivos()
        codigo, saida = self.rodar("--aplicar", texto=EDICAO.replace("AAA111", "CCC333") + PENDENTE.replace("BBB222", "AAA111"))
        self.assertEqual(1, codigo, saida)
        self.assertIn("cabeçalho normativo", saida)
        self.assertEqual(antes, self.arquivos())

    def test_corpo_com_linha_parecida_com_impressao(self):
        self.editar("Art. 1º Texto.", "Art. 1º Texto.\nsha256_extrator: outro")
        self.assert_intocada(atualizar.DIFERE)

    def test_caminho_diferente_mostra_os_dois(self):
        gerada = self.norma.name
        self.norma = self.norma.rename(self.norma.with_name("outro-nome.md"))
        saida = self.assert_intocada(atualizar.OUTRO_CAMINHO)
        self.assertIn("outro-nome.md", saida)
        self.assertIn(gerada, saida)

    def test_outro_pdf_nao_atualiza_nada(self):
        self.editar(hashlib.sha256(PDF).hexdigest(), "outro")
        antes = self.arquivos()
        codigo, saida = self.rodar("--aplicar")
        self.assertEqual(2, codigo, saida)
        self.assertEqual(antes, self.arquivos())

    def test_lista_publicada_nao_gerada_e_gerada_nao_publicada(self):
        antes = self.arquivos()
        codigo, saida = self.rodar("--aplicar", texto=EDICAO.replace("AAA111", "CCC333"))
        self.assertEqual(1, codigo, saida)
        self.assertIn(atualizar.NAO_GERADA, saida)
        self.assertIn(atualizar.NAO_PUBLICADA, saida)
        self.assertEqual(antes, self.arquivos())

    def test_ato_pendente_nao_impede_e_a_edicao_deixa_de_ser_recusada(self):
        def verificar():
            with extracao(EDICAO):
                municipal.RAIZ = str(self.raiz / "municipais")
                municipal.texto_do_pdf(self.pdf)
                municipal.verificar_edicao_reconciliada(FONTE)

        with self.assertRaises(RuntimeError):
            verificar()
        codigo, saida = self.rodar("--aplicar", texto=EDICAO + PENDENTE)
        self.assertEqual(0, codigo, saida)
        verificar()

    def test_norma_alterada_durante_a_comparacao_nao_e_gravada(self):
        with extracao(EDICAO):
            normas = atualizar.avaliar(self.pdf, FONTE, DATA, self.raiz)
        self.editar("Art. 1º Texto.", "Art. 1º Outro.")
        antes = self.arquivos()
        with self.assertRaises(RuntimeError):
            atualizar.aplicar(normas, self.raiz)
        self.assertEqual(antes, self.arquivos())

    def test_sem_cadastro_local_nao_consulta_a_rede(self):
        (self.raiz / "municipais/_indice/ibge-municipios.json").unlink()
        codigo, saida = self.rodar()
        self.assertEqual(2, codigo, saida)
        self.assertIn("cadastro IBGE", saida)


if __name__ == "__main__":
    unittest.main()
