"""Links para os repositórios de legislação: criação, percursos das pastas e leitura do index."""
import contextlib
from functools import partial
import io
import json
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

import auditar
from clones_de_teste import Arvore, escrever, git
import coletor
import converter_constituicao
import corrigir_datas_invalidas
import corrigir_ocr
import estatisticas
import ligar_repositorios
import montar_repositorio
import normalizar
from plano import Item
import progresso
import reconverter
import reocr
from repositorios import LIGACOES, exigir_links, faltando

ESTADUAL = 'leis-ordinarias/2000/lei-1-2000.md'
NORMA = ('---\ntitulo: "Lei 1"\nuf: "AC"\ntipo: "Lei Ordinária"\nnumero: "1"\ndata: 1700-01-01\n'
         'versao_texto: "original"\nfonte: "https://exemplo.gov.br/1"\nbaixado_em: 2026-01-01\n'
         '---\n# Lei 1\n\nTexto obtido por OCR\n')


def silencio(funcao, *args):
    saida = io.StringIO()
    with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(saida):
        return funcao(*args), saida.getvalue()


class LigarTest(unittest.TestCase):
    def setUp(self):
        self.arvore = Arvore(self)
        self.raiz = self.arvore.raiz

    def ligar(self):
        return silencio(ligar_repositorios.main, self.raiz)

    def test_cria_os_links_dos_clones_presentes_e_repetir_nao_muda(self):
        codigo, saida = self.ligar()
        self.assertEqual(codigo, 0)
        self.assertIn('9 de 58 links prontos (9 criados agora)', saida)
        self.assertIn('falta o clone legislacao-to', saida)
        self.assertIn('9 de 58 links prontos (0 criados agora)', self.ligar()[1])
        self.assertEqual(len(faltando(self.raiz)), 49)

    def test_refaz_link_quebrado_ou_para_outro_lugar(self):
        (self.raiz / 'federal').symlink_to('nao-existe')
        (self.raiz / 'tratados').symlink_to(self.arvore.pasta / 'legislacao-ac')
        self.ligar()
        self.assertNotIn('federal', faltando(self.raiz))
        self.assertNotIn('tratados', faltando(self.raiz))

    def test_remove_link_para_outro_lugar_mesmo_sem_o_clone(self):
        (self.raiz / 'estaduais').mkdir()
        (self.raiz / 'estaduais/TO').symlink_to(self.arvore.pasta / 'legislacao-ac/estaduais')
        self.ligar()
        self.assertFalse((self.raiz / 'estaduais/TO').is_symlink())

    def test_nao_altera_pasta_nem_arquivo_real(self):
        escrever(self.raiz / 'federal/meu.md')
        escrever(self.raiz / 'constituicao.md', 'minha')
        codigo, saida = self.ligar()
        self.assertEqual(codigo, 1)
        self.assertIn('AVISO: federal', saida)
        self.assertTrue((self.raiz / 'federal/meu.md').is_file())
        self.assertEqual((self.raiz / 'constituicao.md').read_text(), 'minha')
        self.assertTrue((self.raiz / 'tratados').is_symlink())

    def test_clone_apagado_conta_como_link_faltando(self):
        self.ligar()
        shutil.rmtree(self.arvore.pasta / 'legislacao-ac')
        self.assertIn('estaduais/AC', faltando(self.raiz))

    def test_gitignore_cobre_todos_os_links_e_o_git_fica_limpo(self):
        for clone in {c for c, _ in LIGACOES.values()}:
            if not (self.arvore.pasta / clone).exists():
                self.arvore.clone(clone)
        escrever(self.raiz / 'municipais/_falhas.jsonl', '')
        git(self.raiz, 'add', '.')
        git(self.raiz, 'commit', '-qm', 'base')
        self.assertIn('58 de 58', self.ligar()[1])
        self.assertEqual(git(self.raiz, 'status', '--porcelain', '--untracked-files=all'), '')
        self.assertIn('municipais/_falhas.jsonl', git(self.raiz, 'ls-files'))

    def test_constituicao_e_gravada_no_clone_e_continua_link(self):
        self.ligar()
        destino = self.raiz / 'constituicao.md'
        with patch.object(converter_constituicao, 'DESTINO', destino), \
                patch.object(coletor, 'exigir_links', partial(exigir_links, raiz=self.raiz)), \
                patch.object(converter_constituicao, 'documento', return_value='# nova\n'), \
                patch.object(sys, 'argv', ['x']):
            converter_constituicao.main()
        self.assertTrue(destino.is_symlink())
        self.assertEqual((self.arvore.pasta / 'legislacao-federal/constituicao.md').read_text(), '# nova\n')


class PercursoTest(unittest.TestCase):
    """Cada script que parte de uma pasta acima dos links tem de achar o documento."""

    def setUp(self):
        self.arvore = Arvore(self)
        self.raiz = self.arvore.raiz
        escrever(self.arvore.pasta / 'legislacao-ac/estaduais' / ESTADUAL, NORMA)
        silencio(ligar_repositorios.main, self.raiz)
        self.caminho = 'estaduais/AC/' + ESTADUAL

    def com_raiz(self, modulo, funcao, *args):
        with patch.object(modulo, 'RAIZ', str(self.raiz)):
            return silencio(funcao, *args)

    def test_auditar(self):
        with patch.object(auditar, 'RAIZ', self.raiz):
            self.assertEqual([n for n, _ in auditar.documentos(['estaduais'], False)], [self.caminho])

    def test_progresso(self):
        item = Item('setor', 'estaduais', 'estaduais', 10, 1, 'fonte')
        with patch.object(progresso, 'RAIZ', str(self.raiz)), patch.object(progresso, 'PLANO', [item]):
            medidas, _ = progresso.medir()
            fora = progresso.orfas(set())
        self.assertEqual(medidas[0][1], 1)
        self.assertEqual(fora['estaduais/AC/leis-ordinarias'], 1)

    def test_normalizar(self):
        with patch.object(normalizar, 'RAIZ', str(self.raiz)):
            saida = silencio(normalizar.main, False)[1]
        self.assertIn('arquivos: 2;', saida)  # a norma e a Constituição

    def test_estatisticas(self):
        self.assertEqual(self.com_raiz(estatisticas, estatisticas.coletar)[0]['por_uf']['AC'], 1)

    def test_corrigir_datas_invalidas(self):
        self.assertIn(self.caminho, self.com_raiz(corrigir_datas_invalidas, corrigir_datas_invalidas.main, False)[1])

    def test_corrigir_ocr(self):
        with patch.object(corrigir_ocr, 'MARCA', 'Texto obtido por OCR'):
            self.assertIn('arquivos de OCR: 1;', self.com_raiz(corrigir_ocr, corrigir_ocr.main, False)[1])

    def test_reocr(self):
        base = str(self.raiz / 'estaduais')
        escrever(self.arvore.pasta / 'legislacao-ac/estaduais/_fonte/leis-ordinarias/2000/lei-1-2000.html.gz', '')
        self.assertEqual(len(list(reocr.arquivos_com_ocr([base]))), 1)
        self.assertEqual(len(reocr.mapa_de_fontes([base])), 1)

    def test_montar_repositorio(self):
        with patch.object(montar_repositorio, 'RAIZ', str(self.raiz)):
            self.assertIn(self.caminho, [n[1] for n in montar_repositorio.normas()])


class IndiceTest(unittest.TestCase):
    def setUp(self):
        self.arvore = Arvore(self)
        self.raiz = self.arvore.raiz
        self.ac = self.arvore.pasta / 'legislacao-ac'
        silencio(ligar_repositorios.main, self.raiz)

    def staged(self):
        with patch.object(auditar, 'RAIZ', self.raiz):
            return list(auditar.documentos([], True))

    def test_le_o_stage_dos_clones_com_o_caminho_deste_repositorio(self):
        escrever(self.ac / 'estaduais' / ESTADUAL, 'no index\n')
        escrever(self.ac / 'estaduais/README.md')
        escrever(self.ac / 'estaduais/_fonte/x.md')
        escrever(self.ac / 'fora.md')
        escrever(self.arvore.pasta / 'legislacao-federal/federal/leis/lei.md', 'federal\n')
        git(self.ac, 'add', '-f', '.')
        git(self.arvore.pasta / 'legislacao-federal', 'add', 'federal')
        escrever(self.ac / 'estaduais' / ESTADUAL, 'alterado depois\n')
        escrever(self.raiz / 'federal.md')
        git(self.raiz, 'add', 'federal.md')
        self.assertEqual(self.staged(), [('federal/leis/lei.md', 'federal\n'),
                                         ('estaduais/AC/' + ESTADUAL, 'no index\n')])

    def test_sem_nada_no_stage_nao_le_nada(self):
        self.assertEqual(self.staged(), [])

    def test_auditar_municipal_compara_o_stage_com_o_index_completo(self):
        self.arvore.copiar_scripts()
        municipais = self.ac / 'municipais/cidade/leis-ordinarias/2000'
        meta = {'municipio': 'Cidade', 'uf': 'AC', 'codigo_identificador': 'X1', 'fonte': 'https://exemplo/d'}
        texto = '---\n' + ''.join(f'{k}: {json.dumps(v)}\n' for k, v in meta.items()) + '---\n# Lei\n'
        escrever(municipais / 'lei-1.md', texto)
        git(self.ac, 'add', '.')
        git(self.ac, 'commit', '-qm', 'base')
        escrever(municipais / 'lei-2.md', texto)
        git(self.ac, 'add', '.')
        (self.raiz / 'ibge.json').write_text(json.dumps(
            [{'id': 1, 'nome': 'Cidade', 'regiao-imediata': {'regiao-intermediaria': {'UF': {'sigla': 'AC'}}}}]))
        for modo, escopo in ((['--staged'], {'alterados_index': 1, 'demais_index': 1}),
                             ([], {'alterados_index': 0, 'demais_index': 0})):
            with self.subTest(modo=modo):
                subprocess.run([sys.executable, '-I', str(self.raiz / 'scripts/auditar_municipal.py'), *modo,
                                '--ibge', str(self.raiz / 'ibge.json'), '--saida', str(self.raiz / 's.json')],
                               capture_output=True, text=True)
                resultado = json.loads((self.raiz / 's.json').read_text())
                self.assertEqual((resultado['arquivos'], resultado['escopo_index']), (2, escopo))


class SoFederalTest(unittest.TestCase):
    def test_normalizar_funciona_sem_nenhuma_uf(self):
        arvore = Arvore(self, clones=('legislacao-federal',))
        silencio(ligar_repositorios.main, arvore.raiz)
        with patch.object(normalizar, 'RAIZ', str(arvore.raiz)):
            self.assertIn('arquivos: 1;', silencio(normalizar.main, False)[1])


    def test_reconverter_funciona_sem_nenhuma_uf(self):
        arvore = Arvore(self, clones=('legislacao-federal',))
        silencio(ligar_repositorios.main, arvore.raiz)
        with patch.object(reconverter, 'RAIZ', str(arvore.raiz)), \
                patch.object(reconverter, 'RAIZ_ESTADUAIS', str(arvore.raiz / 'estaduais')), \
                patch.object(sys, 'argv', ['x']):
            silencio(reconverter.main)


class SignatariosTest(unittest.TestCase):
    def test_vem_da_base_publicada_e_nao_do_git_deste_repositorio(self):
        pessoas, autores = estatisticas.signatarios_publicados()
        self.assertEqual((autores, len(pessoas), pessoas[0][1]), (5414, 15, 4247))


class ProgressoSemLinksTest(unittest.TestCase):
    def test_nao_grava_relatorio_se_faltar_link(self):
        arvore = Arvore(self)
        silencio(ligar_repositorios.main, arvore.raiz)
        with patch.object(progresso, 'RAIZ', str(arvore.raiz)), patch.object(sys, 'argv', ['x']), \
                self.assertRaisesRegex(SystemExit, 'faltam os links .*estaduais/TO'):
            progresso.main()
        self.assertFalse((arvore.raiz / 'PROGRESSO.md').exists())


@unittest.skipUnless(shutil.which('rg'), 'precisa de rg')
class BuscaMunicipalTest(unittest.TestCase):
    """As buscas com rg precisam entrar nos links, que o .gitignore esconde."""

    def test_acha_documento_atras_do_link(self):
        import reconciliar_diarios_municipais as reconciliar
        arvore = Arvore(self)
        silencio(ligar_repositorios.main, arvore.raiz)
        escrever(arvore.pasta / 'legislacao-ac/municipais/cidade/lei.md', 'fonte: "https://exemplo/d"\n')
        escrever(arvore.pasta / 'legislacao-ac/municipais/_fonte/copia.md', 'fonte: "https://exemplo/d"\n')
        executar = subprocess.run

        def sem_rtk(comando, **opcoes):
            return executar(comando[2:] if comando[0] == 'rtk' else comando, **opcoes)

        with patch.object(subprocess, 'run', sem_rtk):
            achados = reconciliar.arquivos_da_fonte(arvore.raiz, 'https://exemplo/d')
        self.assertEqual(achados, [arvore.raiz / 'municipais/AC/cidade/lei.md'])


if __name__ == '__main__':
    unittest.main()
