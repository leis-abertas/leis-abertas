"""Liberação, por código, de ato com cabeçalho normativo pendente; sem rede."""
import hashlib
import json
import unittest

import test_atualizar_impressoes_municipais as base
import test_reconciliar_substituicao_municipal as substituicao
from classificador_municipal import PENDENTE

# o ato pendente vem depois da norma AAA111 já publicada
BLOCO = "Art. 1º Texto.\nLEI Nº 8 que trata de assunto citado,\n"


class Liberacao(substituicao.Edicao):
    def setUp(self):
        super().setUp()
        self.publicar()
        self.texto = base.EDICAO + BLOCO + "Código Identificador:DDD444\n"
        with base.extracao(self.texto):
            atos = substituicao.reconciliar.classificar(
                self.texto, {}, substituicao.reconciliar.dt.date.fromisoformat(base.DATA))
            self.shas = {a.codigo: hashlib.sha256(a.bloco.encode()).hexdigest() for a in atos}

    def revisao(self, codigo, sha=None, **listas):
        caminho = self.raiz / "revisao.json"
        alerta = {"fonte": base.FONTE, "codigo": codigo, "confirmar_alerta_cabecalho": True}
        sha = sha or self.shas.get(codigo)
        if sha:
            alerta["sha256_bloco"] = sha
        caminho.write_text(json.dumps({"alertas": [alerta], **listas}))
        return ("--aplicar", "--revisao", str(caminho))

    def test_sem_liberacao_nao_grava_e_informa_o_sha(self):
        self.assert_recusada("--aplicar")
        falha, = self.rodar()[2]["falhas"]
        self.assertEqual((PENDENTE, self.shas["DDD444"]), (falha["erro"], falha["sha256_bloco"]))

    def test_liberado_grava_sem_criar_norma_e_fica_registrado(self):
        codigo, saida, manifesto = self.rodar(*self.revisao("DDD444"))
        self.assertEqual(0, codigo, saida)
        self.assertEqual(["AAA111"], [a["codigo"] for a in manifesto["acoes"]])
        ledger = json.loads((self.raiz / "municipais/_reparos_colunas.json").read_text())
        prova, = ledger["reconciliacoes"][-1]["provas"]
        self.assertEqual((base.FONTE, "DDD444", self.shas["DDD444"]),
                         (prova["fonte"], prova["codigo"], prova["sha256_bloco"]))

    def test_bloco_mudado_perde_a_liberacao(self):
        saida = self.assert_recusada(*self.revisao("DDD444", sha="0" * 64))
        self.assertIn("SHA do bloco diverge", saida)

    def test_recusa_codigo_sem_erro_de_cabecalho(self):
        self.texto += "PORTARIA Nº 2\nDesigna servidor.\nCódigo Identificador:FFF666\n"
        portaria = hashlib.sha256("PORTARIA Nº 2\nDesigna servidor.\n".encode()).hexdigest()
        casos = (("ZZZ999", None), ("ZZZ999", "0" * 64), ("FFF666", portaria))
        for codigo, sha in casos:
            with self.subTest(codigo=codigo, sha=sha):
                saida = self.assert_recusada(*self.revisao(codigo, sha))
                self.assertIn(f"- {codigo}: liberação recusada: código sem erro de cabeçalho", saida)

    def test_recusa_ato_com_outro_erro(self):
        self.texto += "RESOLUÇÃO Nº 7 – CMAS\nArt. 1º Sem ano.\nCódigo Identificador:EEE555\n"
        sha = hashlib.sha256("RESOLUÇÃO Nº 7 – CMAS\nArt. 1º Sem ano.\n".encode()).hexdigest()
        saida = self.assert_recusada(*self.revisao("EEE555", sha))
        self.assertIn("- EEE555: liberação recusada: código sem erro de cabeçalho", saida)

    def test_recusa_codigo_de_norma_publicada_mesmo_com_retirada(self):
        self.texto = base.EDICAO.replace("LEI Nº 1, DE 1 DE MARÇO DE 2025\n", BLOCO)
        sha = self.rodar()[2]["falhas"][0]["sha256_bloco"]
        retirada = {"fonte": base.FONTE, "codigo": "AAA111", "confirmar_retirada": True, "sha256_bloco": sha,
                    "arquivo_anterior": str(self.norma.relative_to(self.raiz)),
                    "sha256_anterior": hashlib.sha256(self.norma.read_bytes()).hexdigest()}
        saida = self.assert_recusada(*self.revisao("AAA111", sha, retiradas=[retirada]))
        self.assertIn("- AAA111: liberação recusada: código de norma publicada", saida)


if __name__ == "__main__":
    unittest.main()
