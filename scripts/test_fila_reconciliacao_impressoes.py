"""A fila offline carimba e confere os módulos do classificador, sem rodar a reconciliação."""
import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import classificador_municipal as classificador
import fila_reconciliacao_municipal as fila


class ImpressoesDaFila(unittest.TestCase):
    def test_inclui_os_modulos_do_classificador(self):
        vistas = {}

        def executar(edicao, chave, raiz, saida, fingerprints):
            vistas.update(fingerprints)
            return {"estado": "preparado"}

        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            indice = pasta / "municipais/_indice/ibge-municipios.json"
            indice.parent.mkdir(parents=True)
            indice.write_text("[]")
            (pasta / "edicao.pdf").write_bytes(b"%PDF")
            edicao = {"pdf": str(pasta / "edicao.pdf"), "fonte": "https://exemplo/d", "data": "2025-06-01",
                      "sha256_pdf": hashlib.sha256(b"%PDF").hexdigest(), "prova_calendario": True}
            (pasta / "inventario.json").write_text(json.dumps({"edicoes": [edicao]}))
            argumentos = ["x", "--inventario", str(pasta / "inventario.json"), "--saida", str(pasta / "saida"),
                          "--raiz", str(pasta)]
            with mock.patch.object(fila, "executar", executar), mock.patch.object(sys, "argv", argumentos), \
                    contextlib.redirect_stdout(io.StringIO()):
                fila.main()
            registro = next(iter(json.loads((pasta / "saida/checkpoint.json").read_text()).values()))

        self.assertLessEqual({arquivo.name for arquivo in classificador.ARQUIVOS}, set(vistas))
        self.assertIn("comparar_normas_municipais.py", vistas)
        self.assertEqual(classificador.CLASSIFICADOR_SHA, registro["sha256_classificador"])


if __name__ == "__main__":
    unittest.main()
