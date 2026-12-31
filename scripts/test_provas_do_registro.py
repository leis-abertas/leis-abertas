"""O que o registro das reconciliações cita está versionado e confere."""
import hashlib
import json
import subprocess
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def provas(entrada):
    """(caminho, sha256) do manifesto e do arquivo de revisão."""
    yield entrada["manifesto"], entrada["sha256_manifesto"]
    if entrada["revisao"]:
        yield entrada["revisao"]["arquivo"], entrada["revisao"]["sha256"]


class Provas(unittest.TestCase):
    def test_manifestos_e_revisoes_estao_no_git_com_o_sha_informado(self):
        versionados = set(subprocess.run(["git", "-C", str(REPO), "ls-files", "-z", "municipais/_indice"],
                                         capture_output=True, text=True, check=True).stdout.split("\0"))
        registro = json.loads((REPO / "municipais/_reparos_colunas.json").read_text())
        for entrada in registro["reconciliacoes"]:
            for caminho, sha in provas(entrada):
                with self.subTest(caminho=caminho):
                    self.assertIn(caminho, versionados)
                    self.assertEqual(sha, hashlib.sha256((REPO / caminho).read_bytes()).hexdigest())


if __name__ == "__main__":
    unittest.main()
