import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import comum
import extrair_diario_municipal as extrator
import mapa_glifos
from pular import pular_se_faltar

sys.path.insert(0, str(Path(__file__).resolve().parent / "estados"))
import pdf_texto_fiel  # noqa: E402


def cmap(*faixas):
    corpo = "\n".join(faixas)
    return f"begincmap\n{len(faixas)} beginbfrange\n{corpo}\nendbfrange\nendcmap".encode()


class CorrigirCmapTest(unittest.TestCase):
    def test_faixa_sequencial_vira_travessoes_e_aspas(self):
        for fim, esperado in (("00B3", ["<00B3> <00B3> <201C>"]),
                              ("00B4", ["<00B3> <00B4> <201C>"]),
                              ("00B6", ["<00B3> <00B4> <201C>", "<00B5> <00B6> <2018>"])):
            with self.subTest(fim=fim):
                corrigido = mapa_glifos.corrigir_cmap(cmap("<0003> <0003> <0020>", f"<00B1> <{fim}> <2013>"))
                self.assertEqual(corrigido, cmap("<0003> <0003> <0020>", "<00B1> <00B2> <2013>", *esperado))

    def test_faixa_que_comeca_nas_aspas(self):
        for fim, esperado in (("00B5", ["<00B3> <00B4> <201C>", "<00B5> <00B5> <2018>"]),
                              ("00B6", ["<00B3> <00B4> <201C>", "<00B5> <00B6> <2018>"])):
            with self.subTest(fim=fim):
                self.assertEqual(mapa_glifos.corrigir_cmap(cmap(f"<00B3> <{fim}> <201C>")), cmap(*esperado))

    def test_outras_faixas_ficam_como_estao(self):
        for faixa in ("<00B1> <00B2> <2013>", "<00B1> <00B7> <2013>", "<028A> <028A> <2015>", "<00B3> <00B4> <201C>"):
            with self.subTest(faixa=faixa):
                self.assertEqual(mapa_glifos.corrigir_cmap(cmap(faixa)), cmap(faixa))


class PdfCorrigidoTest(unittest.TestCase):
    @pular_se_faltar()
    def setUp(self):
        import pypdf  # noqa: F401

        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pdf = Path(pasta.name) / "a.pdf"

    def escrever(self, faixa):
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

        escritor = PdfWriter()
        pagina = escritor.add_blank_page(100, 100)
        mapa = DecodedStreamObject()
        mapa.set_data(cmap(faixa))
        fonte = DictionaryObject({NameObject("/ToUnicode"): escritor._add_object(mapa)})
        fontes = DictionaryObject({NameObject("/F1"): escritor._add_object(fonte)})
        pagina[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): fontes})
        escritor.write(self.pdf)

    def mapas(self, caminho):
        from pypdf import PdfReader, PdfWriter

        escritor = PdfWriter(clone_from=PdfReader(caminho))
        return [mapa.get_data() for mapa in mapa_glifos.mapas_de_fontes(escritor)]

    def test_entrega_uma_copia_corrigida_sem_tocar_no_original(self):
        self.escrever("<00B1> <00B4> <2013>")
        original = self.pdf.read_bytes()
        with mapa_glifos.pdf_corrigido(self.pdf) as lido:
            self.assertNotEqual(lido, self.pdf)
            self.assertEqual(self.mapas(lido), [cmap("<00B1> <00B2> <2013>", "<00B3> <00B4> <201C>")])
        self.assertEqual(self.pdf.read_bytes(), original)

    def test_pdf_sem_o_defeito_e_lido_do_original(self):
        self.escrever("<028A> <028A> <2015>")
        with mapa_glifos.pdf_corrigido(self.pdf) as lido:
            self.assertEqual(lido, self.pdf)

    def test_pdf_que_o_pypdf_nao_abre_e_lido_do_original_com_aviso(self):
        self.pdf.write_bytes(b"%PDF quebrado")
        with self.assertLogs("mapa_glifos", "WARNING"), mapa_glifos.pdf_corrigido(self.pdf) as lido:
            self.assertEqual(lido, self.pdf)

    def test_fonte_com_mapa_nomeado_nao_cancela_a_correcao(self):
        from pypdf import PdfReader, PdfWriter
        from pypdf.generic import DictionaryObject, NameObject

        self.escrever("<00B1> <00B4> <2013>")
        escritor = PdfWriter(clone_from=PdfReader(self.pdf))
        nomeada = DictionaryObject({NameObject("/ToUnicode"): NameObject("/Identity-H")})
        escritor.pages[0]["/Resources"]["/Font"][NameObject("/F2")] = escritor._add_object(nomeada)
        escritor.write(self.pdf)
        with mapa_glifos.pdf_corrigido(self.pdf) as lido:
            self.assertNotEqual(lido, self.pdf)

    def test_o_extrator_municipal_e_o_leitor_estadual_entregam_a_copia_ao_pdftotext(self):
        self.escrever("<00B1> <00B4> <2013>")
        lidos = []

        def pdftotext(comando, **_):
            lidos.append(self.mapas(comando[-2]))
            raise InterruptedError

        for extrair in (lambda: extrator.texto_colunas(self.pdf),
                        lambda: pdf_texto_fiel.extrair_camada_textual(self.pdf.read_bytes())):
            with mock.patch.object(extrator.subprocess, "check_output", return_value=b"[]"), \
                    mock.patch.object(subprocess, "run", pdftotext), self.assertRaises(InterruptedError):
                extrair()
        self.assertEqual(lidos, [[cmap("<00B1> <00B2> <2013>", "<00B3> <00B4> <201C>")]] * 2)

    def test_os_coletores_entregam_a_copia_ao_pdftotext(self):
        self.escrever("<00B1> <00B4> <2013>")
        lidos = []

        def pdftotext(comando, **_):
            lidos.append(self.mapas(comando[-2]))
            return subprocess.CompletedProcess(comando, 0, stdout=b"texto")

        with mock.patch.object(comum.subprocess, "run", pdftotext):
            comum.extrair_texto(self.pdf.read_bytes())
        self.assertEqual(lidos, [[cmap("<00B1> <00B2> <2013>", "<00B3> <00B4> <201C>")]])


if __name__ == "__main__":
    unittest.main()
