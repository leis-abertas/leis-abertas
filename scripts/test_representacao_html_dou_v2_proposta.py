"""Regressões privadas da representação v2; sem rede ou escritas no acervo."""
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import representacao_html_dou as v1
from representacao_html_dou_v2_proposta import (
    MODO_HTML_NATIVO_V2, representar_fragmento, assinatura_dom,
)


class RepresentacaoV2(unittest.TestCase):
    def test_compatibilidade_v1_byte_a_byte(self):
        exemplos = ['<div class="texto-dou"><p>A 0,5%; -10,00.  \n\n B</p></div>']
        for fonte in exemplos:
            self.assertEqual(v1.representar_fragmento(fonte, modo=v1.MODO_HTML_NATIVO),
                             representar_fragmento(fonte, modo=v1.MODO_HTML_NATIVO))

    def test_rejeita_elementos_e_css_sensiveis(self):
        for extra in ['<pre>A\n\n B</pre>', '<textarea>A</textarea>', '<xmp>A</xmp>',
                      '<plaintext>A', '<listing>A</listing>'] + [
                      '<p style="white-space: '+css+'">A\n\n B</p>'
                      for css in ['pre', 'pre-wrap', 'pre-line', 'break-spaces', 'inherit', 'preserve']]:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                representar_fragmento('<div class="texto-dou">'+extra+'</div>', modo=MODO_HTML_NATIVO_V2)

    def test_todos_gates_v1_continuam(self):
        for extra in ['<script>A</script>', '<p hidden>A</p>', '<del>A</del>',
                      '<p style="text-decoration:line-through">A</p>', '<img src="a">',
                      '<p onclick="x()">A</p>', '<p style="display:none">A</p>']:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                representar_fragmento('<div class="texto-dou">'+extra+'</div>', modo=MODO_HTML_NATIVO_V2)

    def test_atributos_intactos_e_modo_explicito(self):
        fonte = '<div class="texto-dou"><table><tr><td colspan="2" data-k="A &amp; B">0\n\n -1,00</td></tr></table></div>'
        novo = representar_fragmento(fonte, modo=MODO_HTML_NATIVO_V2)
        self.assertEqual(assinatura_dom(fonte), assinatura_dom(novo))
        self.assertIn('colspan="2" data-k="A &amp; B"', novo)
        with self.assertRaises(ValueError):
            representar_fragmento(fonte, modo='desconhecido')


if __name__ == '__main__':
    unittest.main()
