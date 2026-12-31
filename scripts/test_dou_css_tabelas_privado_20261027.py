"""Gates privados: tabela HTML5 por linha e risco visual sem inferência jurídica."""
from pathlib import Path
import copy
import re
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parent))
from pular import pular_se_faltar
with pular_se_faltar():
    from auditar_dou_css_tabelas_privado_20261027 import matrizes,riscos,ROOT


class AuditoriaPrivada(unittest.TestCase):
    def test_oculto_tachado_e_css_contextual(self):
        for f in ['<p hidden>A</p>','<p aria-hidden="true">A</p>',
                  '<p style="visibility:hidden">A</p>','<del>A</del>',
                  '<p style="text-decoration:line-through">A</p>']:
            self.assertTrue(riscos('<div class="texto-dou">'+f+'</div>',''))
        self.assertTrue(riscos('<div class="texto-dou"><p class="x">A</p></div>',
                               '<style>.x {display:none}</style>'))
        self.assertFalse(riscos('<div class="texto-dou"><p>A - 0,5%.</p></div>',''))

    def test_mesmas_celulas_globais_em_linhas_diferentes_nao_passam(self):
        a,_=matrizes('<table><tr><td>A</td><td>B</td></tr><tr><td>C</td></tr></table>')
        b,_=matrizes('<table><tr><td>A</td></tr><tr><td>B</td><td>C</td></tr></table>')
        self.assertEqual([c['texto'] for t in a for r in t for c in r],
                         [c['texto'] for t in b for r in t for c in r])
        self.assertNotEqual(a,b)

    def test_mesclagem_e_papel_celula_preservados_no_comparador(self):
        a,_=matrizes('<table><tr><td colspan="2" rowspan="2">0</td></tr></table>')
        b=copy.deepcopy(a);b[0][0][0]['colspan']='1'
        self.assertNotEqual(a,b)
        b=copy.deepcopy(a);b[0][0][0]['tag']='th'
        self.assertNotEqual(a,b)

if __name__=='__main__':unittest.main()
