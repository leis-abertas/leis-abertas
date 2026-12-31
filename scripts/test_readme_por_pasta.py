"""O README de cada pasta é documentação: nenhum medidor ou auditor pode tratá-lo como norma."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import auditar
from clones_de_teste import Arvore, escrever, git
from ligar_repositorios import ligar
from plano import Item
import progresso
import relatorio

NORMA = 'federal/decretos/1990/dec-1-1990.md'


class ReadmePorPastaTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name)
        for nome in (NORMA, 'federal/README.md', 'federal/decretos/README.md', 'scripts/README.md'):
            destino = self.raiz / nome
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text('# Texto\n')

    def test_progresso_ignora_readme(self):
        item = Item('setor', 'decretos', 'federal/decretos', 10, 1, 'fonte')
        with patch.object(progresso, 'RAIZ', str(self.raiz)), patch.object(progresso, 'PLANO', [item]):
            disco, cobertas = progresso.medir()
            fora_disco = progresso.orfas(cobertas)
        self.assertEqual(disco[0][1], 1)
        self.assertEqual(dict(fora_disco), {})

    def test_auditar_ignora_readme(self):
        with patch.object(auditar, 'RAIZ', self.raiz):
            self.assertEqual([n for n, _ in auditar.documentos(['federal'], False)], [NORMA])

    def test_auditar_staged_ignora_readme(self):
        arvore = Arvore(self)
        federal = arvore.pasta / 'legislacao-federal'
        for nome in (NORMA, 'federal/README.md', 'federal/decretos/README.md'):
            escrever(federal / nome)
        git(federal, 'add', '.')
        ligar(arvore.raiz, 'federal')
        with patch.object(auditar, 'RAIZ', arvore.raiz):
            self.assertEqual([n for n, _ in auditar.documentos([], True)], [NORMA])

    def test_relatorio_ignora_readme(self):
        por_tipo, _ = relatorio.contar(str(self.raiz / 'federal'))
        self.assertEqual(dict(por_tipo), {'decretos': 1})

    def test_auditar_municipal_ignora_readme(self):
        arvore = Arvore(self)
        arvore.copiar_scripts()
        clone = arvore.pasta / 'legislacao-ac'
        escrever(clone / 'municipais/README.md')
        git(clone, 'add', '.')
        ligar(arvore.raiz, 'municipais/AC')
        (arvore.raiz / 'ibge.json').write_text('[]')
        (arvore.raiz / 'lista.txt').write_text('municipais/AC/README.md\n')
        for modo in (['--staged'], ['--lista', str(arvore.raiz / 'lista.txt')]):
            with self.subTest(modo=modo[0]):
                saida = subprocess.run(
                    [sys.executable, '-I', str(arvore.raiz / 'scripts/auditar_municipal.py'), *modo,
                     '--ibge', str(arvore.raiz / 'ibge.json'), '--saida', str(arvore.raiz / 'saida.json')],
                    capture_output=True, text=True)
                self.assertEqual(saida.returncode, 0, saida.stderr)
                self.assertEqual(json.loads(saida.stdout)['arquivos'], 0)


if __name__ == '__main__':
    unittest.main()
