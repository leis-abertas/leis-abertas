import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

from repositorios import LIGACOES, RAIZ

# git falso: cria o clone; no ES, imita o checkout que falha e deixa só o .git
GIT = '''#!/bin/sh
[ -e "$3" ] && exit 128
mkdir -p "$3/.git"
case "$3" in *-es) exit 1 ;; esac
touch "$3/README.md"
'''


class ListaDosScripts(unittest.TestCase):
    def test_scripts_de_clonagem_tem_todos_os_repositorios(self):
        clones = sorted({clone for clone, _ in LIGACOES.values()})
        for nome, lista in (('sh', r'TODOS="(.+?)"'), ('cmd', r'"TODOS=(.+?)"')):
            with self.subTest(nome):
                texto = (RAIZ / f'scripts/clonar_repositorios.{nome}').read_text(encoding='utf-8')
                todos = re.search(lista, texto).group(1).split()
                self.assertEqual(sorted(f'legislacao-{n}' for n in todos), clones)


@unittest.skipIf(os.name == 'nt', 'testa o script de macOS e Linux')
class ClonarRepositorios(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.pasta = Path(temp.name).resolve()
        for nome, texto in (('git', GIT), ('python3', '#!/bin/sh\n')):
            (self.pasta / nome).write_text(texto)
            (self.pasta / nome).chmod(0o755)
        shutil.copy(RAIZ / 'scripts/clonar_repositorios.sh', self.pasta)

    def rodar(self, *nomes):
        return subprocess.run(
            ['/bin/sh', 'clonar_repositorios.sh', *nomes], cwd=self.pasta, capture_output=True,
            text=True, env={**os.environ, 'PATH': f'{self.pasta}:{os.environ["PATH"]}'})

    def clonados(self):
        return sorted(p.name for p in (self.pasta / 'leis-abertas').iterdir())

    def test_clona_o_codigo_e_so_as_ufs_pedidas_na_pasta_base(self):
        self.assertEqual(self.rodar('AC').returncode, 0)
        self.assertEqual(self.clonados(), ['legislacao-ac', 'leis-abertas'])

    def test_sem_argumento_clona_todos(self):
        self.rodar()
        self.assertEqual(len(self.clonados()), 29)

    def test_checkout_incompleto_continua_como_falha_na_segunda_vez(self):
        for _ in range(2):
            resultado = self.rodar('es')
            self.assertEqual(resultado.returncode, 1)
            self.assertIn('legislacao-es', resultado.stderr)

    def test_recusa_nome_desconhecido_sem_clonar(self):
        self.assertEqual(self.rodar('xx').returncode, 2)
        self.assertFalse((self.pasta / 'leis-abertas').exists())


if __name__ == '__main__':
    unittest.main()
