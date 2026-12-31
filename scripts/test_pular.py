import tomllib
import unittest

from pular import DEPENDENCIAS, RAIZ, pular_se_faltar

MODULO_DO_PACOTE = {"fonttools": "fontTools", "markdown-it-py": "markdown_it",
                    "pdfminer.six": "pdfminer", "pillow": "PIL"}


def levantar(erro):
    with pular_se_faltar():
        raise erro


class PularSeFaltar(unittest.TestCase):
    def test_arquivo_do_acervo_ausente_pula_com_o_caminho(self):
        with self.assertRaisesRegex(unittest.SkipTest, "municipais/nao-existe.md"):
            with pular_se_faltar():
                (RAIZ / "municipais/nao-existe.md").read_bytes()

    def test_dependencia_nao_instalada_pula_com_o_nome(self):
        with self.assertRaisesRegex(unittest.SkipTest, "lxml"):
            levantar(ModuleNotFoundError(name="lxml"))

    def test_outros_erros_continuam_falhando(self):
        for erro in (FileNotFoundError(2, "x", str(RAIZ / "scripts/nao-existe.py")),
                     FileNotFoundError(2, "x", "/fora/municipais/a.md"),
                     FileNotFoundError("sem nome de arquivo"),
                     ModuleNotFoundError(name="modulo_do_projeto"),
                     ModuleNotFoundError(name="lxml.submodulo_que_sumiu"),
                     ValueError("outro")):
            # assertRaises(Exception) captura também o SkipTest, que senão só marcaria o teste como pulado.
            with self.subTest(erro=erro):
                with self.assertRaises(Exception) as capturado:
                    levantar(erro)
                self.assertIs(capturado.exception, erro)

    def test_dependencias_conferem_com_o_pyproject(self):
        dados = tomllib.loads((RAIZ / "pyproject.toml").read_text(encoding="utf-8"))
        grupos = [dados["project"]["dependencies"], *dados["dependency-groups"].values()]
        pacotes = {item.split("==")[0] for grupo in grupos for item in grupo if isinstance(item, str)}
        self.assertEqual({MODULO_DO_PACOTE.get(p, p) for p in pacotes}, set(DEPENDENCIAS))


if __name__ == "__main__":
    unittest.main()
