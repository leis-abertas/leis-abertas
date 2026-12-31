"""O `.venv` do uv fica na raiz e traz `.md` de licença, que não são normas."""
import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import corrigir_datas_invalidas
import estatisticas
import montar_repositorio
import normalizar


class AmbienteVirtualIgnoradoTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        licenca = Path(tmp.name) / '.venv/lib/LICENSE.md'
        licenca.parent.mkdir(parents=True)
        licenca.write_text('---\ndata: 2999-01-01\n---\nLicença\n')
        (Path(tmp.name) / 'estaduais').mkdir()
        for modulo in (corrigir_datas_invalidas, estatisticas, montar_repositorio, normalizar):
            raiz = patch.object(modulo, 'RAIZ', tmp.name)
            raiz.start()
            self.addCleanup(raiz.stop)

    def saida(self, funcao):
        with contextlib.redirect_stdout(io.StringIO()) as texto:
            funcao(False)
        return texto.getvalue()

    def test_estatisticas_e_historico(self):
        self.assertEqual(estatisticas.coletar()['total'], 0)
        self.assertEqual(montar_repositorio.normas(), [])

    def test_manutencao(self):
        self.assertIn('arquivos: 0;', self.saida(normalizar.main))
        self.assertIn('0 datas impossíveis', self.saida(corrigir_datas_invalidas.main))


if __name__ == '__main__':
    unittest.main()
