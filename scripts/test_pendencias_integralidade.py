import json
from pathlib import Path
import tempfile
import unittest

from pendencias_integralidade import REGISTRO, carregar


class RegistroTest(unittest.TestCase):
    def test_recusa_registro_ambiguo_ou_sem_evidencia(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / REGISTRO
            p.parent.mkdir(parents=True)
            item = {'path': '../fora.md', 'sha256_md': 'a' * 64, 'motivo': 'pendente', 'evidencia': 'fonte'}
            for entradas in ([item], [{**item, 'path': 'federal/a.md', 'evidencia': ''}],
                             [{**item, 'path': 'federal/a.md'}] * 2):
                p.write_text(json.dumps({'pendentes': entradas}))
                with self.subTest(entradas=entradas), self.assertRaises(ValueError):
                    carregar(Path(tmp))


if __name__ == '__main__':
    unittest.main()
