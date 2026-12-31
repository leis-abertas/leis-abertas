"""O que entra no CLASSIFICADOR_SHA não depende de rede, escrita nem de outros módulos do projeto."""
import ast
import datetime as dt
import hashlib
import sys
import unittest
from pathlib import Path
from unittest import mock

import classificador_municipal as classificador

NOMES = {arquivo.stem for arquivo in classificador.ARQUIVOS}
EDICAO = Path(__file__).resolve().parent / "dados/classificador_municipal/edicao.txt"


def importados(arquivo):
    for no in ast.walk(ast.parse(arquivo.read_text(encoding="utf-8"))):
        if isinstance(no, ast.Import):
            yield from (alias.name.split(".")[0] for alias in no.names)
        elif isinstance(no, ast.ImportFrom):
            yield no.module.split(".")[0]


class ModulosDoClassificador(unittest.TestCase):
    def test_so_importam_a_biblioteca_padrao_e_uns_aos_outros(self):
        for arquivo in classificador.ARQUIVOS:
            with self.subTest(arquivo=arquivo.name):
                self.assertEqual(set(), set(importados(arquivo)) - sys.stdlib_module_names - NOMES)

    def test_o_sha_cobre_exatamente_esses_arquivos(self):
        conteudo = b"".join(arquivo.read_bytes() for arquivo in classificador.ARQUIVOS)

        self.assertEqual({"classificador_municipal", "vocabulario", "data_extenso", "data_do_corpo"}, NOMES)
        self.assertEqual(hashlib.sha256(conteudo).hexdigest(), classificador.CLASSIFICADOR_SHA)

    def test_classificar_nao_usa_rede_nem_grava(self):
        texto = EDICAO.read_text(encoding="utf-8")
        proibido = AssertionError("o classificador não pode usar rede nem arquivos")
        with mock.patch("socket.socket", side_effect=proibido), mock.patch("builtins.open", side_effect=proibido), \
                mock.patch("io.open", side_effect=proibido), mock.patch("os.open", side_effect=proibido):
            atos = list(classificador.classificar(texto, {"PR": {"lapa": "LAPA"}}, dt.date(2025, 6, 1)))

        self.assertEqual(13, len(atos))


if __name__ == "__main__":
    unittest.main()
