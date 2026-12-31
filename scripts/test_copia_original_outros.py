"""O envio nos coletores de tratados, RFB, DOU, jurisprudência, tributária de SP e PE, sem rede."""
import argparse
import datetime as dt
import gzip
import hashlib
import io
import json
import unittest
from contextlib import redirect_stdout
from unittest import mock

import baixar_dou as dou
import baixar_jurisprudencia as juris
import baixar_rfb as rfb
import baixar_sumulas_trf4 as trf4
import baixar_tratados as tratados
import baixar_tributaria_sp as tributaria
from test_copia_original import PDF, Base, Cliente

def cabecalho(md):
    return md.read_text().split("---")[1].strip().splitlines()


def depois_da_fonte(md):
    linhas = cabecalho(md)
    inicio = next(i for i, linha in enumerate(linhas) if linha.startswith("fonte:")) + 1
    return dict(linha.split(": ", 1) for linha in linhas[inicio:inicio + 3])


def sha(dados):
    return f'"{hashlib.sha256(dados).hexdigest()}"'


class Coletores(Base):
    def setUp(self):
        super().setUp()
        self.cliente = Cliente()

    def raiz(self, modulo, valor):
        remendo = mock.patch.object(modulo, "RAIZ", valor)
        remendo.start()
        self.addCleanup(remendo.stop)

    def test_tratado(self):
        self.ligar(self.cliente)
        self.raiz(tratados, self.pasta)
        html = b"<p>Art. 1 " + b"texto " * 400 + b"</p>"
        with mock.patch.object(tratados, "baixar", return_value=html):
            tratados.processar(None, {"url": "https://h/a.htm", "categoria": "oit", "titulo": "C", "indice": "i"})

        md = self.pasta / "oit" / "a.md"
        self.assertEqual(sha(html), depois_da_fonte(md)["arquivo_sha256"])
        self.assertEqual("leis-abertas-federal-tratados-oit-sem-ano", self.cliente.enviados[0][0])

    def rfb_processar(self):
        self.raiz(rfb, self.pasta)
        url = rfb.CORPO + "5/visao/original"
        anexo_url = rfb.CORPO + "5/anexo/9"
        resposta = b'{"idAto": 5}'
        rfb.salvar(rfb.cache_sijut(url, ".json.gz"), gzip.compress(resposta))
        rfb.salvar(rfb.cache_sijut(anexo_url, ".pdf.gz"), gzip.compress(PDF))
        doc = {"idAto": 5, "epigrafeCompleta": "Portaria 1", "_anexos_pdf": [rfb.cache_sijut(anexo_url, ".pdf.gz")],
               "epigrafe": {"tipoAto": {"idTipoAto": rfb.TIPOS[0], "nomeTipoAto": "Portaria"}, "dataAto": "2020-01-02"}}
        with mock.patch.object(rfb, "obter", return_value=doc), mock.patch.object(rfb, "extrair", return_value="x"), \
                mock.patch.object(rfb, "encontrar_equivalente", return_value=(None, None)):
            rfb.processar(None, {"idAto": 5, "anoAto": 2020, "dataAto": "02/01/2020"})
        return self.pasta / "2020" / "01" / "rfb-sijut-5.md", resposta

    def test_rfb_envia_a_resposta_e_o_anexo(self):
        self.ligar(self.cliente)

        md, resposta = self.rfb_processar()

        campos = depois_da_fonte(md)
        self.assertEqual((sha(resposta), str(len(resposta))), (campos["arquivo_sha256"], campos["arquivo_bytes"]))
        self.assertEqual(["leis-abertas-federal-reguladores-rfb-2020"] * 2, [i for i, _ in self.cliente.enviados])

    def test_rfb_desligado_nao_grava_campo(self):
        md, _ = self.rfb_processar()

        self.assertNotIn("arquivo_", md.read_text())

    def test_dou(self):
        self.ligar(self.cliente)
        self.raiz(dou, str(self.pasta))
        html = b'<div class="texto-dou"><p>Art. 1 Texto.</p></div></section>'
        ato = {"urlTitle": "portaria-1", "title": "PORTARIA N 1", "artType": "Portaria"}
        with mock.patch.object(dou, "http", return_value=(200, html)):
            self.assertEqual("ok", dou.processar(ato, dt.date(2020, 1, 2), None, set())[0])

        md = next(self.pasta.rglob("*.md"))
        self.assertEqual(sha(html), depois_da_fonte(md)["arquivo_sha256"])

    def test_tributaria_envia_html_e_anexo_e_descreve_o_html(self):
        self.ligar(self.cliente)
        self.raiz(tributaria, self.pasta)
        html = ('<div class="col s12 customStyle">x<div class="bx-mensagem '
                'Anexo nº <a href="a">162347694</a>').encode()
        uf = {"regiao-intermediaria": {"UF": {"sigla": "SP"}}}
        for rel, dados in (
                ("municipais/_indice/ibge-municipios.json",
                 json.dumps([{"id": 3550308, "nome": "São Paulo", "regiao-imediata": uf}]).encode()),
                ("municipais/_fonte/capitais/sao-paulo/decreto-65599-2026.html", html),
                ("municipais/_fonte/capitais/sao-paulo/decreto-65599-2026-anexo.pdf", PDF),
                ("scripts/dados/sp-tributaria-65599-tabelas.json",
                 json.dumps({"sha256_pdf": tributaria.sha(PDF), "paginas": {}}).encode())):
            (self.pasta / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.pasta / rel).write_bytes(dados)
        decreto = "65.599 OUTUBRO 2026 Art. 1º Art. 2º Consolidação das Leis Tributárias"
        with mock.patch.object(tributaria, "convert", return_value=decreto), \
                mock.patch.object(tributaria, "transcricao_anexo", return_value="Anexo Único Art. 1 IPTU ISS"), \
                redirect_stdout(io.StringIO()):
            tributaria.ColetorTributariaSP().coletar([])

        md = next(self.pasta.glob("municipais/SP/**/*.md"))
        self.assertEqual(sha(html), depois_da_fonte(md)["arquivo_sha256"])
        self.assertEqual(["leis-abertas-sp-sao-paulo-decretos-2026"] * 2, [i for i, _ in self.cliente.enviados])

    def test_catalogo_trf4_vai_uma_vez_so(self):
        self.ligar(self.cliente)
        self.raiz(trf4, self.pasta)
        catalogo = "".join(f"<strong>SÚMULA {n}</strong><br>{'enunciado ' * 4}<br>DJ 01/02/2000<br>"
                           for n in (1, 2)) + "</div>"
        bruto = catalogo.encode("cp1252")
        (self.pasta / "_fonte/trf4").mkdir(parents=True)
        (self.pasta / "_fonte/trf4/sumulas.html").write_bytes(bruto)
        argumentos = argparse.Namespace(rps=None, refazer=False)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(0, trf4.ColetorSumulasTrf4().coletar(argumentos))

        md = self.pasta / "trf4/sumulas/sumula-2.md"
        self.assertEqual(sha(bruto), depois_da_fonte(md)["arquivo_sha256"])
        self.assertEqual(1, len(self.cliente.enviados))

    def test_bnp_usa_a_resposta_crua_e_o_cache_regravado_nao_vira_original(self):
        self.ligar(self.cliente)
        self.raiz(juris, str(self.pasta))
        registro = {"orgao": "TSE", "tipo": "SUM", "nr": 1, "id": "a"}
        bruto = b'{"total":1,"resultados":[{"orgao":"TSE","tipo":"SUM","nr":1,"id":"a"}]}'
        resposta = mock.MagicMock()
        resposta.__enter__.return_value.read.return_value = bruto
        md = self.pasta / "outros-tribunais/tse/sumula-1.md"
        with mock.patch.object(juris.urllib.request, "urlopen", return_value=resposta), redirect_stdout(io.StringIO()):
            juris.bnp_stf(mock.Mock(), tribunal="TSE")
            self.assertEqual(sha(bruto), depois_da_fonte(md)["arquivo_sha256"])
            md.unlink()
            juris.bnp_stf(mock.Mock(), tribunal="TSE")

        self.assertIn(registro["id"], md.read_text())
        self.assertNotIn("arquivo_", md.read_text())

    def test_complemento_tnu_poe_os_campos_depois_da_fonte(self):
        self.ligar(self.cliente)
        self.raiz(juris, str(self.pasta))
        pdf = self.pasta / "_fonte/tnu/manual-admissibilidade-recursal.pdf"
        pdf.parent.mkdir(parents=True)
        pdf.write_bytes(PDF)
        with mock.patch.object(juris.json, "load", return_value={
                "fonte": "u", "sha256": hashlib.sha256(PDF).hexdigest(),
                "sumulas": [{"numero": n, "data_publicacao": "", "pagina_pdf": 1, "texto": "t"} for n in range(84, 90)]}), \
                redirect_stdout(io.StringIO()):
            juris.tnu_sumulas_complementares(None)

        self.assertEqual(sha(PDF), depois_da_fonte(self.pasta / "tnu/sumulas/sumula-84.md")["arquivo_sha256"])
        self.assertEqual(1, len(self.cliente.enviados))


if __name__ == "__main__":
    unittest.main()
