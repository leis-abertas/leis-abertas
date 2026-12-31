"""A reconciliação só substitui norma publicada com confirmação; sem rede."""
import contextlib
import io
import json
import re
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock

import reconciliar_diarios_municipais as reconciliar
import test_atualizar_impressoes_municipais as base
from classificador_municipal import CLASSIFICADOR_SHA

DUAS = base.EDICAO + "LEI Nº 2, DE 2 DE MARÇO DE 2025\nArt. 1º Outra.\nCódigo Identificador:CCC333\n"
CONFIRMA = ("--aplicar", "--confirmar-substituicao", "AAA111")


class Edicao(unittest.TestCase):
    """Publica uma edição numa pasta temporária e roda a reconciliação sobre ela; sem testes."""

    def setUp(self):
        base.Atualizacao.setUp(self)
        # o extrator falso não grava o cache que o ledger lê depois de aplicar
        _, metadados = reconciliar.caminhos_cache(self.pdf)
        metadados.write_text(json.dumps({"sha256_texto": "texto", "sha256_extrator": "novo"}))

    editar = base.Atualizacao.editar
    arquivos = base.Atualizacao.arquivos
    texto = base.EDICAO

    def publicar(self):
        """Publica as normas da edição; devolve a primeira."""
        with base.extracao(self.texto, "antigo"):
            dados, manifesto = reconciliar.preparar(self.pdf, base.FONTE, base.DATA, self.raiz, self.raiz / "saida")
        self.normas = {}
        for acao in dados["acoes"]:
            norma = self.normas[acao["codigo"]] = self.raiz / acao["destino"]
            norma.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(manifesto.parent / acao["destino"], norma)
            texto = norma.read_text().replace(CLASSIFICADOR_SHA, "velho")
            norma.write_text(re.sub(r"(?m)^baixado_em: .*$", "baixado_em: 2020-01-01", texto))
        return self.normas["AAA111"]

    def rodar(self, *extras, texto=None):
        argumentos = ["x", "--pdf", str(self.pdf), "--fonte", base.FONTE, "--data", base.DATA,
                      "--raiz", str(self.raiz), "--saida", str(self.raiz / "saida"), *extras]
        saida = io.StringIO()
        with base.extracao(texto or self.texto), mock.patch.object(sys, "argv", argumentos), \
                contextlib.redirect_stdout(saida):
            codigo = reconciliar.main()
        resumo = json.loads(saida.getvalue().splitlines()[-1])  # a fila lê a última linha
        return codigo, saida.getvalue(), json.loads(Path(resumo["manifesto"]).read_text())

    def assert_recusada(self, *extras):
        antes = self.arquivos()
        codigo, saida, manifesto = self.rodar(*extras)
        self.assertEqual(1, codigo, saida)
        self.assertEqual("requer_revisao", manifesto["estado"])
        self.assertEqual(antes, self.arquivos())
        return saida


class Substituicao(Edicao):
    def test_corrigida_a_mao_sem_confirmacao_nao_grava(self):
        self.editar("Art. 1º Texto.", "Art. 1º Texto — corrigido.")
        for extras in (("--aplicar",), ()):
            saida = self.assert_recusada(*extras)
            self.assertIn(self.norma.name, saida)
            self.assertIn("AAA111", saida)
            self.assertIn("-Art. 1º Texto — corrigido.", saida)
            self.assertEqual("--aplicar" in extras, "nada foi gravado" in saida, saida)

    def test_com_confirmacao_substitui(self):
        self.editar("Art. 1º Texto.", "Art. 1º Texto — corrigido.")
        codigo, saida, manifesto = self.rodar(*CONFIRMA)
        self.assertEqual(0, codigo, saida)
        self.assertEqual("aplicado", manifesto["estado"])
        self.assertNotIn("nada foi gravado", saida)
        self.assertNotIn("corrigido", self.norma.read_text())
        self.assertIn("-Art. 1º Texto — corrigido.", saida)

    def test_so_impressoes_nao_pedem_confirmacao(self):
        codigo, saida, _ = self.rodar("--aplicar")
        self.assertEqual(0, codigo, saida)
        self.assertNotIn("substituição", saida)

    def test_linha_de_impressao_ausente_nao_pede_confirmacao(self):
        self.norma.write_text(re.sub(r"(?m)^sha256_extrator: .*\n", "", self.norma.read_text()))
        codigo, saida, _ = self.rodar("--aplicar")
        self.assertEqual(0, codigo, saida)

    def test_norma_nova_nao_pede_confirmacao(self):
        codigo, saida, _ = self.rodar("--aplicar", texto=DUAS)
        self.assertEqual(0, codigo, saida)
        self.assertNotIn("substituição", saida)

    def test_caminho_novo_exige_confirmacao(self):
        gerada = self.norma.name
        self.norma = self.norma.rename(self.norma.with_name("outro-nome.md"))
        self.assertIn("caminho novo: ", self.assert_recusada("--aplicar"))
        codigo, saida, _ = self.rodar(*CONFIRMA)
        self.assertEqual(0, codigo, saida)
        self.assertFalse(self.norma.exists())
        self.assertTrue(self.norma.with_name(gerada).exists())

    def test_mesmo_codigo_em_dois_arquivos_aceita_uma_confirmacao(self):
        shutil.copyfile(self.norma, self.norma.with_name("sobra.md"))
        codigo, saida, _ = self.rodar(*CONFIRMA)
        self.assertEqual(0, codigo, saida)

    def test_confirmacao_desnecessaria_falha(self):
        for codigo in ("AAA111", "ZZZ999"):
            saida = self.assert_recusada("--aplicar", "--confirmar-substituicao", codigo)
            self.assertIn("nada foi gravado", saida)
            self.assertIn(f"- {codigo}: confirmação de substituição sem diferença", saida)


class VariasNormas(Edicao):
    texto = DUAS

    def test_confirmar_so_uma_nao_grava_nenhuma(self):
        for norma in self.normas.values():
            norma.write_text(norma.read_text().replace("Art. 1º", "Art. 1°"))
        self.assert_recusada(*CONFIRMA)


if __name__ == "__main__":
    unittest.main()
