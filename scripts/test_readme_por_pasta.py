"""O README de cada pasta é documentação: nenhum medidor ou auditor pode tratá-lo como norma."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import auditar
from plano import Item
import progresso
import relatorio

SCRIPTS = Path(__file__).resolve().parent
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
        subprocess.run(['git', 'init', '-q', tmp.name], check=True)
        subprocess.run(['git', 'add', '.'], cwd=self.raiz, check=True)

    def test_progresso_ignora_readme(self):
        item = Item('setor', 'decretos', 'federal/decretos', 10, 1, 'fonte')
        with patch.object(progresso, 'RAIZ', str(self.raiz)), patch.object(progresso, 'PLANO', [item]):
            index, fora_index = progresso.medir_git()
            disco, cobertas = progresso.medir()
            fora_disco = progresso.orfas(cobertas)
        self.assertEqual((index[0][1], disco[0][1]), (1, 1))
        self.assertEqual((dict(fora_index), dict(fora_disco)), ({}, {}))

    def test_auditar_ignora_readme(self):
        # sem HEAD, a árvore vazia faz o papel de commit anterior do --staged
        subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@exemplo.com', 'commit', '-q',
                        '--allow-empty', '--only', '-m', 'base'], cwd=self.raiz, check=True)
        with patch.object(auditar, 'RAIZ', self.raiz):
            for staged in (True, False):
                with self.subTest(staged=staged):
                    self.assertEqual([n for n, _ in auditar.documentos(['federal'], staged)], [NORMA])

    def test_relatorio_ignora_readme(self):
        por_tipo, _ = relatorio.contar(str(self.raiz / 'federal'))
        self.assertEqual(dict(por_tipo), {'decretos': 1})

    def test_auditar_municipal_ignora_readme(self):
        # --staged lê o repositório onde o script está, por isso ele roda a partir de uma cópia
        for nome in ('auditar.py', 'auditar_municipal.py', 'comum.py', 'html2md.py', 'ritmo.py'):
            shutil.copy(SCRIPTS / nome, self.raiz / 'scripts')
        (self.raiz / 'municipais').mkdir()
        (self.raiz / 'municipais/README.md').write_text('# Texto\n')
        subprocess.run(['git', 'add', '.'], cwd=self.raiz, check=True)
        subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@exemplo.com', 'commit', '-q',
                        '-m', 'base'], cwd=self.raiz, check=True)
        (self.raiz / 'ibge.json').write_text('[]')
        (self.raiz / 'lista.txt').write_text('municipais/README.md\n')
        for modo in (['--staged'], ['--lista', str(self.raiz / 'lista.txt')]):
            with self.subTest(modo=modo[0]):
                saida = subprocess.run(
                    [sys.executable, '-I', str(self.raiz / 'scripts/auditar_municipal.py'), *modo,
                     '--ibge', str(self.raiz / 'ibge.json'), '--saida', str(self.raiz / 'saida.json')],
                    capture_output=True, text=True)
                self.assertEqual(saida.returncode, 0, saida.stderr)
                self.assertEqual(json.loads(saida.stdout)['arquivos'], 0)


if __name__ == '__main__':
    unittest.main()
