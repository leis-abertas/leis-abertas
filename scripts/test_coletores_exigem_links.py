"""Todo coletor para antes de gravar quando falta o link para o repositório de legislação."""
import ast
import runpy
import datetime as dt
from functools import partial
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import baixar_municipal
from coletor import Coletor
import coletor
import fila_organicas_sapl
import materializar_textos_articulados_sapl as materializar
from repositorios import CODIGO_SEM_LINK, exigir_links

SCRIPTS = Path(__file__).resolve().parent
LOTE = re.compile(r"privado|proposta|_v\d|20\d\d")
# só guarda capturas em municipais/_fonte, neste repositório; não grava normas
NAO_GRAVAM_NORMAS = {"baixar_textos_articulados_sapl.py"}

# coletor -> argumentos mínimos para chegar à conferência dos links
COLETORES = {
    **{f"{nome}.py": [] for nome in (
        "baixar_camara", "baixar_capitais_documentos", "baixar_dpl_planalto", "baixar_federal",
        "baixar_jurisprudencia", "baixar_organicas_sapl", "baixar_planalto", "baixar_regimentos",
        "baixar_rfb", "baixar_rsf_coletaneas", "baixar_rsf_data_incerta", "baixar_rsf_historicas",
        "baixar_rsf69_1978", "baixar_sumulas_trf4", "baixar_tratados", "baixar_tributaria_sp",
        "converter_constituicao",
        "converter_organica_aracaju", "converter_organica_curitiba", "converter_organica_fortaleza",
        "converter_organica_goiania", "converter_organica_joao_pessoa")},
    "baixar_dou.py": ["--de", "2026-01-01", "--ate", "2026-01-01"],
    "baixar_rsf_administrativo.py": ["1"],
    "baixar_rsf_anais.py": ["urn", "url", "1"],
    "baixar_rsf_conselhos.py": ["url"],
    "baixar_rsf_diarios.py": ["urn", "1", "1"],
    **{f"estados/{nome}.py": [] for nome in (
        "ap", "ba", "ce", "ce_legislativo", "df", "go", "ma", "ma_cbm", "mg", "ms", "mt", "pa", "pe",
        "pr", "rj", "rj_constituicao", "rn", "rs", "sc", "sp", "spl_agape", "to_historico")},
    "estados/coletar_pe_infralegal.py": ["--indice", "i.json", "--lote", "20260101-001"],
    "estados/sapl.py": ["baixar", "PB"],
}
# descobre a UF só ao ler o diário: tem teste próprio
UF_SO_NO_DIARIO = "baixar_municipal.py"


def coletores_no_disco():
    candidatos = [*SCRIPTS.glob("baixar_*.py"), *SCRIPTS.glob("coletar_*.py"), *SCRIPTS.glob("converter_*.py"),
                  *(p for p in SCRIPTS.glob("estados/*.py")
                    if not p.name.startswith(("auditar_", "test_"))
                    and re.search(r"\b(executar|gravar)\(|^import pe$", p.read_text(), re.M))]
    return {str(p.relative_to(SCRIPTS)) for p in candidatos
            if not LOTE.search(p.name)} - NAO_GRAVAM_NORMAS


class ColetoresTest(unittest.TestCase):
    def test_todo_coletor_esta_na_lista(self):
        self.assertEqual(coletores_no_disco(), {*COLETORES, UF_SO_NO_DIARIO},
                         "coletor novo: estenda Coletor e inclua-o neste teste")

    def test_cada_coletor_estende_o_contrato(self):
        for nome in coletores_no_disco():
            with self.subTest(coletor=nome):
                classes = [c for c in ast.parse((SCRIPTS / nome).read_text()).body if isinstance(c, ast.ClassDef)
                           and any(getattr(base, "id", "") == "Coletor" for base in c.bases)]
                self.assertEqual(len(classes), 1)
                self.assertNotIn("rodar", [f.name for f in classes[0].body if isinstance(f, ast.FunctionDef)],
                                 "rodar() é o fluxo comum: não o substitua")

    def test_global_fica_no_metodo_que_atribui(self):
        for nome in coletores_no_disco():
            with self.subTest(coletor=nome):
                metodos = [f for c in ast.parse((SCRIPTS / nome).read_text()).body if isinstance(c, ast.ClassDef)
                           for f in c.body if isinstance(f, ast.FunctionDef)]
                declarados = {f: {n for no in ast.walk(f) if isinstance(no, ast.Global) for n in no.names}
                              for f in metodos}
                for metodo in metodos:
                    atribuidos = {n.id for n in ast.walk(metodo)
                                  if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
                    esquecidos = atribuidos & set().union(*declarados.values()) - declarados[metodo]
                    self.assertEqual(esquecidos, set(), metodo.name)

    def test_cada_coletor_para_sem_o_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp) / "leis-abertas"
            shutil.copytree(SCRIPTS, raiz / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
            # se faltar a conferência, a rede tem de falhar em vez de alcançar uma fonte real
            ambiente = {**os.environ, "http_proxy": "http://127.0.0.1:9", "https_proxy": "http://127.0.0.1:9"}
            for coletor, argumentos in COLETORES.items():
                with self.subTest(coletor=coletor):
                    saida = subprocess.run(
                        [sys.executable, "-I", "-B", str(raiz / "scripts" / coletor), *argumentos],
                        capture_output=True, text=True, timeout=60, env=ambiente)
                    self.assertEqual(saida.returncode, CODIGO_SEM_LINK, saida.stderr[-600:])
                    self.assertIn("falta o link", saida.stderr[-600:])
                    self.assertEqual([p.name for p in raiz.iterdir()], ["scripts"], "gravou antes de conferir")
                    self.assertIn("clone legislacao-", saida.stderr[-600:])

    def test_diario_municipal_para_antes_de_gravar_a_uf_sem_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            dia = dt.date(2026, 1, 2)
            pdf = Path(tmp) / "municipais/_fonte/assoc" / f"{dia}.pdf"
            pdf.parent.mkdir(parents=True)
            pdf.write_bytes(b"%PDF")
            sem_norma = "AVISO\nCódigo Identificador:1\n"
            norma = ("ESTADO DA PARAÍBA\nPREFEITURA MUNICIPAL DE CIDADE\n\nLEI Nº 1, DE 1 DE MARÇO DE 2025\n"
                     "Código Identificador:2\n")
            falsos = dict(
                RAIZ=str(Path(tmp) / "municipais"), exigir_links=partial(exigir_links, raiz=tmp),
                municipios_ibge=lambda: {"PB": {"cidade": "CIDADE"}}, associacoes=lambda limite: [("assoc", "url")],
                edicoes_historicas=lambda *a: [("https://exemplo/d", dia, "")],
                verificar_edicao_reconciliada=lambda link: None)
            with patch.multiple(baixar_municipal, **falsos), patch.object(sys, "argv", ["x"]), \
                    patch.object(baixar_municipal.ritmo, "registrar_paradas_em"), \
                    patch("builtins.print") as imprimir:
                with patch.object(baixar_municipal, "texto_do_pdf", lambda pdf: sem_norma):
                    baixar_municipal.main()  # ato que não é norma não exige o link
                with patch.object(baixar_municipal, "texto_do_pdf", lambda pdf: norma), \
                        self.assertRaises(SystemExit):
                    baixar_municipal.main()
            self.assertIn("legislacao-pb", str(imprimir.call_args_list))

    def test_fila_nao_da_o_host_por_feito_sem_o_link(self):
        sem_link = type("Saida", (), {"returncode": CODIGO_SEM_LINK})
        item = {"codigo_ibge": "1", "url": "https://casa.leg.br"}
        with tempfile.TemporaryDirectory() as tmp, patch("builtins.print"), \
                patch.object(fila_organicas_sapl.subprocess, "run", lambda *a, **k: sem_link):
            resultados = fila_organicas_sapl.executar_host("casa.leg.br", [item], "organicas", Path(tmp))
        self.assertEqual(resultados, [(item, None)])

    def test_fila_municipal_para_no_primeiro_ano_sem_o_link(self):
        chamadas = []
        sem_link = type("Saida", (), {"returncode": CODIGO_SEM_LINK})
        with patch.object(sys, "argv", ["x", "--ano-inicial", "2025"]), patch("builtins.print"), \
                patch("subprocess.run", lambda *a, **k: chamadas.append(a) or sem_link), \
                self.assertRaises(SystemExit) as saida:
            runpy.run_path(str(SCRIPTS / "fila_municipal.py"))
        self.assertEqual((saida.exception.code, len(chamadas)), (CODIGO_SEM_LINK, 1))

    def test_materializar_para_antes_de_criar_a_saida(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = Path(tmp)
            (raiz / "municipais/_indice").mkdir(parents=True)
            (raiz / "municipais/_indice/ibge-municipios.json").write_text(
                '[{"id": 1, "regiao-imediata": {"regiao-intermediaria": {"UF": {"sigla": "PB"}}}}]')
            (raiz / "manifesto.json").write_text('{"fontes": []}')
            (raiz / "resultados.jsonl").write_text('{"aprovado_nestes_gates": true, "codigo_ibge": "1"}')
            argv = ["x", "--gates", tmp, "--saida", str(raiz / "saida")]
            with patch.object(materializar, "ROOT", raiz), patch.object(sys, "argv", argv), \
                    patch.object(materializar, "exigir_links", partial(exigir_links, raiz=tmp)), \
                    patch("sys.stderr"), self.assertRaises(SystemExit):
                materializar.main()
            self.assertFalse((raiz / "saida").exists())


class ContratoTest(unittest.TestCase):
    def test_coletor_incompleto_nao_pode_ser_criado(self):
        class SemColeta(Coletor):
            def destinos(self, argumentos):
                return []

        with self.assertRaises(TypeError):
            SemColeta()

    def test_nao_coleta_sem_o_link(self):
        chamadas = []

        class Falso(Coletor):
            def destinos(self, argumentos):
                return ["estaduais/AC"]

            def coletar(self, argumentos):
                chamadas.append(argumentos)

        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(coletor, "exigir_links", partial(exigir_links, raiz=tmp)), \
                self.assertRaises(SystemExit):
            Falso().rodar()
        self.assertEqual(chamadas, [])


if __name__ == "__main__":
    unittest.main()
