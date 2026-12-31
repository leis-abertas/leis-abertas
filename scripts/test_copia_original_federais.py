"""O envio nos coletores federais, com cliente falso e sem rede."""
import gzip
import hashlib
import unittest
from pathlib import Path
from unittest import mock

import baixar_camara as camara
import baixar_rsf_coletaneas as coletaneas
import baixar_rsf_conselhos as conselhos
import copia_federal
from test_copia_original import PDF, SHA, Base, Cliente

SCRIPTS = Path(__file__).resolve().parent
# só reproduzem transcrições a partir de arquivos locais: não baixam original
SEM_DOWNLOAD = {"baixar_rsf_data_incerta.py", "baixar_rsf_historicas.py", "baixar_rsf69_1978.py"}


class ColetoresDeTranscricaoLocal(unittest.TestCase):
    def test_os_de_transcricao_local_continuam_sem_rede(self):
        for nome in SEM_DOWNLOAD:
            with self.subTest(nome):
                self.assertNotRegex((SCRIPTS / nome).read_text(encoding="utf-8"), r"\bRede\b|urllib\.request")


class Cabecalho(Base):
    def test_item_vem_da_pasta_e_do_ano_da_norma(self):
        cliente = Cliente()
        self.ligar(cliente)

        copia_federal.campos(PDF, "x/federal/leis-ordinarias/1990/lei-1.md", "lei-1.html.gz")

        self.assertEqual("leis-abertas-federal-leis-ordinarias-1990", cliente.enviados[0][0])

    def test_campos_entram_depois_da_fonte_e_bytes_e_numero(self):
        cab = copia_federal.cabecalho_rsf({"numero": 1, "fonte": "u", "urn": None},
                                          [("arquivo_sha256", SHA), ("arquivo_bytes", 10)])

        self.assertEqual(f'---\nnumero: "1"\nfonte: "u"\narquivo_sha256: "{SHA}"\narquivo_bytes: 10\n'
                         'urn: null\n---\n', cab)

    def test_tomo_de_varias_normas_vai_uma_vez_so(self):
        cliente = Cliente()
        self.ligar(cliente)
        url = "https://www.senado.leg.br/x/1980-1982.pdf"
        with mock.patch.object(coletaneas, "CACHE", self.pasta):
            coletaneas.caminho_do_tomo(url).write_bytes(gzip.compress(PDF))

            self.assertEqual(coletaneas.campos_do_tomo(url, 1980), coletaneas.campos_do_tomo(url, 1980))

        self.assertEqual(1, len(cliente.enviados))


class PaginaDeConselho(Base):
    def test_normas_de_anos_diferentes_compartilham_um_envio(self):
        cliente = Cliente()
        self.ligar(cliente)

        self.assertEqual(conselhos.campos_da_pagina(PDF, "a.html.gz"), conselhos.campos_da_pagina(PDF, "a.html.gz"))

        self.assertEqual(["leis-abertas-federal-resolucoes-senado-sem-ano"], [item for item, _ in cliente.enviados])


class CacheDaCamara(Base):
    URL = "https://www.camara.leg.br/legin/x.html"
    HTML = '<meta charset="windows-1252"><p>Resolução</p>'

    class Rede:
        def __init__(self, bruto):
            self.bruto = bruto

        def get(self, url, **_):
            return 200, self.bruto, "text/html; charset=utf-8"

    def test_guarda_os_bytes_da_fonte_e_reabre_com_o_mesmo_texto_apesar_da_meta(self):
        bruto = self.HTML.encode("utf-8")
        with mock.patch.object(camara, "CACHE", self.pasta):
            primeiro = camara.obter(self.Rede(bruto), self.URL)
            segundo = camara.obter(None, self.URL)

            self.assertEqual(hashlib.sha256(bruto).digest(), hashlib.sha256(camara.original(self.URL)).digest())
        self.assertEqual((self.HTML, self.HTML), (primeiro, segundo))

    def test_cache_antigo_continua_legivel_e_nao_e_enviado(self):
        with mock.patch.object(camara, "CACHE", self.pasta):
            camara.caminho_cache(self.URL).write_bytes(gzip.compress(self.HTML.encode("utf-8")))

            self.assertEqual(self.HTML, camara.obter(None, self.URL))
            self.assertEqual(b"", camara.original(self.URL))


if __name__ == "__main__":
    unittest.main()
