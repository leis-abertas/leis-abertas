"""Sem OCR, o documento que precisa dele não é convertido, nem em parte (issue #5)."""
import io
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import baixar_federal
import baixar_planalto
import baixar_rfb
import baixar_tratados
import comum

PDF = b"%PDF-1.4 escaneado"
CARIMBO = "Assembleia Legislativa do Estado, documento assinado digitalmente. " * 2  # < 300 por página
TEXTO_LONGO = "Art. 1º Esta lei entra em vigor na data de sua publicação. " * 10
RECONHECIDO = "Art. 1º Texto reconhecido pelo programa de OCR, maior que o carimbo. " * 5


class CasoComOcrFalso(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.binario = os.path.join(pasta.name, "ocr")
        for alvo, valor in (("OCR_BIN", self.binario), ("_aviso_ocr_dado", threading.Lock())):
            patcher = mock.patch.object(comum, alvo, valor)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.avisos = io.StringIO()
        redirecionamento = redirect_stderr(self.avisos)
        redirecionamento.__enter__()
        self.addCleanup(redirecionamento.__exit__, None, None, None)

    def instalar(self, script, modo=0o755):
        with open(self.binario, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\n" + script)
        os.chmod(self.binario, modo)

    def converter(self, texto_do_pdf):
        with mock.patch.object(comum, "extrair_texto", return_value=(None, texto_do_pdf)):
            return comum.documento_para_md(PDF)


class SemOcrTest(CasoComOcrFalso):
    def assertRecusado(self, causa):
        for texto in ("", CARIMBO):
            corpo, motivo = self.converter(texto)
            self.assertIsNone(corpo)
            self.assertTrue(motivo.startswith("OCR indisponível: "), motivo)
            self.assertIn(causa, motivo)

    def test_programa_ausente(self):
        self.assertRecusado("não encontrado")

    def test_programa_que_termina_com_erro_nao_aproveita_a_saida_parcial(self):
        self.instalar(f"echo '{RECONHECIDO}'\necho quebrou >&2\nexit 1\n")
        self.assertRecusado("código 1) quebrou")

    def test_arquivo_que_o_programa_nao_abre_e_ilegivel_mesmo_com_carimbo(self):
        self.instalar(f"exit {comum.CODIGO_DOCUMENTO_ILEGIVEL}\n")
        for texto in ("", CARIMBO):
            self.assertEqual(self.converter(texto), (None, "documento ilegível: o OCR não conseguiu abrir o arquivo"))
        self.assertNotIn("[aviso]", self.avisos.getvalue())

    def test_programa_sem_permissao_de_execucao(self):
        self.instalar("exit 0\n", modo=0o644)
        self.assertRecusado("não executa")

    def test_programa_que_excede_o_tempo_limite(self):
        self.instalar("exit 0\n")
        with mock.patch.object(comum.subprocess, "run", side_effect=comum.subprocess.TimeoutExpired("ocr", 1800)):
            self.assertRecusado("tempo limite")

    def test_imagem_sem_tesseract_nem_vision(self):
        with mock.patch.object(comum.shutil, "which", return_value=None):
            corpo, motivo = comum.documento_para_md(b"\x89PNG\r\n\x1a\n")
        self.assertIsNone(corpo)
        self.assertTrue(motivo.startswith("OCR indisponível: "), motivo)

    def test_avisa_uma_vez_por_execucao_com_o_comando_de_compilacao(self):
        # o mock fica fora das threads: aplicá-lo dentro delas não restaura a função original
        with mock.patch.object(comum, "extrair_texto", return_value=(None, "")), ThreadPoolExecutor(4) as ex:
            list(ex.map(comum.documento_para_md, [PDF] * 8))
        self.assertEqual(self.avisos.getvalue().count("[aviso]"), 1)
        self.assertIn("swiftc -O scripts/ocr.swift -o scripts/bin/ocr", self.avisos.getvalue())

    def test_pdf_com_texto_e_html_nao_precisam_do_programa(self):
        corpo, motivo = self.converter(TEXTO_LONGO)
        self.assertIsNone(motivo)
        self.assertIn("Art. 1º", corpo)
        corpo, motivo = comum.documento_para_md(f"<p>{TEXTO_LONGO}</p>".encode(), content_type="text/html")
        self.assertIsNone(motivo)
        self.assertEqual(self.avisos.getvalue(), "")


class ComOcrTest(CasoComOcrFalso):
    def test_usa_o_texto_reconhecido(self):
        self.instalar(f"echo '{RECONHECIDO}'\n")
        corpo, motivo = self.converter(CARIMBO)
        self.assertIsNone(motivo)
        self.assertTrue(corpo.startswith(comum.AVISO_OCR))

    def test_pdf_sem_texto_algum_continua_ilegivel(self):
        self.instalar("exit 0\n")
        self.assertEqual(self.converter(""), (None, "PDF sem texto legível (nem por OCR)"))


class ChamadoresDiretosTest(CasoComOcrFalso):
    def test_federal_registra_o_motivo_e_nao_grava(self):
        with tempfile.TemporaryDirectory() as tmp:
            info = {"md": os.path.join(tmp, "a.md"), "fonte": os.path.join(tmp, "a.gz"), "urn": "u", "slug": "s"}
            meta = {"urn": "u"}
            with mock.patch.object(baixar_federal, "montar", return_value=info), \
                    mock.patch.object(baixar_federal, "obter_metadados", return_value=("u", meta)), \
                    mock.patch.object(baixar_federal, "escolher_texto", return_value={"contentUrl": "https://x/a"}), \
                    mock.patch.object(baixar_federal, "http_get", return_value=(200, PDF)), \
                    mock.patch.object(baixar_federal, "extrair_texto", return_value=(None, CARIMBO)):
                status, _, extra = baixar_federal.processar({"id": 1, "norma": "n"})
            self.assertEqual(status, "sem_texto")
            self.assertTrue(extra["motivo"].startswith("OCR indisponível: "))
            self.assertFalse(os.path.exists(info["md"]))

    def test_rfb_registra_a_falha_do_ocr_e_nao_guarda_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = baixar_rfb.Path(tmp) / "a.pdf.gz"
            cache.write_bytes(baixar_rfb.gzip.compress(PDF))
            with mock.patch.object(baixar_rfb, "cache_sijut", return_value=cache), \
                    mock.patch.object(baixar_rfb.subprocess, "run", return_value=mock.Mock(stdout=b"")), \
                    self.assertRaises(comum.OcrIndisponivel):
                baixar_rfb.anexo_pdf(None, {"idAto": 1}, {"idArquivoBinario": 2})
            self.assertEqual(os.listdir(tmp), ["a.pdf.gz"])

    def test_planalto_registra_a_falha_do_ocr_e_nao_guarda_cache(self):
        link = '<a href="https://www.planalto.gov.br/a.pdf">Download para anexo</a>'
        rede = mock.Mock(**{"get.return_value": (200, PDF, "application/pdf")})
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(baixar_planalto, "RAIZ", tmp), \
                mock.patch("subprocess.run", return_value=mock.Mock(stdout=b"")), \
                self.assertRaises(comum.OcrIndisponivel):
            baixar_planalto.extrair_anexos(link, "https://www.planalto.gov.br/l.htm", rede)

    def test_tratados_propaga_a_falha_e_nao_grava(self):
        with tempfile.TemporaryDirectory() as tmp:
            raiz = baixar_tratados.Path(tmp)
            (raiz / "_fonte").mkdir()
            doc = {"url": "https://x/tratado.pdf", "categoria": "oit", "titulo": "t"}
            saida = mock.Mock(stdout=CARIMBO.encode())
            with mock.patch.object(baixar_tratados, "RAIZ", raiz), \
                    mock.patch.object(baixar_tratados, "baixar", return_value=PDF), \
                    mock.patch.object(baixar_tratados.subprocess, "run", return_value=saida), \
                    self.assertRaises(comum.OcrIndisponivel):
                baixar_tratados.processar(None, doc)
            self.assertFalse((raiz / "oit" / "tratado.md").exists())


def pdf_com_paginas(*lados):
    """PDF mínimo, sem conteúdo, com uma página quadrada de cada lado dado (em pontos)."""
    filhos = " ".join(f"{n} 0 R" for n in range(3, 3 + len(lados)))
    objetos = ["<</Type/Catalog/Pages 2 0 R>>", f"<</Type/Pages/Kids[{filhos}]/Count {len(lados)}>>"]
    objetos += [f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 {lado} {lado}]>>" for lado in lados]
    corpo = "".join(f"{n} 0 obj{objeto}endobj\n" for n, objeto in enumerate(objetos, 1))
    return f"%PDF-1.4\n{corpo}trailer<</Root 1 0 R>>\n%%EOF\n".encode()


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("swiftc"), "o ocr.swift só compila no macOS")
class ProgramaDeOcrTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pasta = tempfile.TemporaryDirectory()
        cls.addClassCleanup(pasta.cleanup)
        cls.binario, cls.pdf = os.path.join(pasta.name, "ocr"), os.path.join(pasta.name, "a.pdf")
        fonte = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ocr.swift")
        subprocess.run(["swiftc", fonte, "-o", cls.binario], check=True, capture_output=True)

    def rodar(self, conteudo):
        with open(self.pdf, "wb") as f:
            f.write(conteudo)
        return subprocess.run([self.binario, self.pdf], capture_output=True)

    def test_arquivo_que_nao_abre_sai_com_o_codigo_de_ilegivel(self):
        r = self.rodar(b"%PDF-1.4 lixo")
        self.assertEqual(r.returncode, comum.CODIGO_DOCUMENTO_ILEGIVEL, r.stderr)

    def test_pagina_que_falha_encerra_com_erro_e_sem_texto(self):
        r = self.rodar(pdf_com_paginas(200, 10_000_000))  # a 2ª é grande demais para desenhar
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("OCR página 2", r.stderr.decode())
        self.assertEqual(r.stdout, b"")


if __name__ == "__main__":
    unittest.main()
