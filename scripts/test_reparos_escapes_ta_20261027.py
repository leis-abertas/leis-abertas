"""Regressões de sinais literais em reparos privados, sem alterar conversores."""
from pathlib import Path
import json
import sys
import unittest
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
from pular import pular_se_faltar
with pular_se_faltar():
    from preparar_reparos_escapes_ta_20261027 import escapar, comparar, sha


class EscapesTA(unittest.TestCase):
    def test_crases_literais_e_rumos_magneticos(self):
        self.assertEqual(escapar('44º40`14" SW; `caput`.'), '44º40\\`14" SW; \\`caput\\`.')

    def test_hifens_antes_de_texto_e_isolados(self):
        self.assertEqual(escapar('- imposto\n\n-\n\nR$ -2,00\n--\n'), '\\- imposto\n\n\\-\n\nR$ -2,00\n--\n')

if __name__ == '__main__':
    unittest.main()
