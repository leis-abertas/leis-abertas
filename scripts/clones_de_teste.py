"""Árvore temporária para testes: o repositório do código e clones de legislação ao lado."""
from pathlib import Path
import shutil
import subprocess
import tempfile

SCRIPTS = Path(__file__).resolve().parent
COPIADOS = ('auditar.py', 'pastas.py', 'auditar_municipal.py', 'comum.py', 'vocabulario.py', 'html2md.py', 'ritmo.py',
            'repositorios.py', 'ligar_repositorios.py', 'copia_original.py', 'internet_archive_client.py', 'mapa_glifos.py')


def git(pasta, *args):
    return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@exemplo.com', *args],
                          cwd=pasta, check=True, capture_output=True, text=True).stdout


def escrever(caminho, texto='# Texto\n'):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(texto)


class Arvore:
    def __init__(self, caso, clones=('legislacao-federal', 'legislacao-ac', 'legislacao-sp')):
        tmp = tempfile.TemporaryDirectory()
        caso.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name).resolve()
        self.raiz = self.pasta / 'leis-abertas'
        self.raiz.mkdir()
        git(self.raiz, 'init', '-q')
        shutil.copy(SCRIPTS.parent / '.gitignore', self.raiz)
        for nome in clones:
            self.clone(nome)

    def clone(self, nome):
        """Cria o clone com as pastas que o código liga."""
        pasta = self.pasta / nome
        internas = (('federal', 'reguladores', 'jurisprudencia', 'tratados')
                    if nome == 'legislacao-federal' else ('estaduais', 'municipais'))
        for interna in internas:
            (pasta / interna).mkdir(parents=True)
        if nome == 'legislacao-federal':
            escrever(pasta / 'constituicao.md')
        git(pasta, 'init', '-q')
        return pasta

    def copiar_scripts(self):
        (self.raiz / 'scripts').mkdir(exist_ok=True)
        for nome in COPIADOS:
            shutil.copy(SCRIPTS / nome, self.raiz / 'scripts')
