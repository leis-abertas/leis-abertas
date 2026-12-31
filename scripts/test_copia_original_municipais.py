"""O envio nos coletores municipais, com cliente falso: nada sai para a rede."""
import datetime as dt
import io
import json
import unittest
from contextlib import redirect_stdout
from unittest import mock

import baixar_capitais_documentos as capitais
import baixar_municipal as municipal
from classificador_municipal import decidir
import baixar_organicas_sapl as organicas
from test_copia_original import PDF, SHA, Base, Cliente

IBGE = [{"id": 1, "nome": "Lapa", "regiao-imediata": {"regiao-intermediaria": {"UF": {"sigla": "PR"}}}}]
CORPO = "Art. 1º Texto de teste."


def chaves(md):
    return [linha.split(":")[0] for linha in md.read_text().split("---")[1].strip().splitlines()]


class Diarios(Base):
    def setUp(self):
        super().setUp()
        pdf = self.pasta / "2026-01-02-1.pdf"
        pdf.write_bytes(PDF)
        extracao = dict.fromkeys(("sha256_pdf", "sha256_extrator", "sha256_texto"), "x")
        for alvo, valor in (("RAIZ", str(self.pasta)), ("EXTRACAO_ATUAL", {**extracao, "pdf": str(pdf)}),
                            ("MUNICIPIOS", {"PR": {"lapa": "LAPA"}})):
            remendo = mock.patch.object(municipal, alvo, valor)
            remendo.start()
            self.addCleanup(remendo.stop)

    def gravar_duas(self):
        for codigo in ("A", "B"):
            bloco = f"LEI Nº 1, DE 1 DE MARÇO DE 2025\n{CORPO}\n"
            ato = decidir("PR", "Lapa", bloco, codigo, municipal.MUNICIPIOS, dt.date(2026, 1, 2))
            municipal.gravar(ato, dt.date(2026, 1, 2), "https://x")
        return sorted(self.pasta.glob("PR/**/*.md"))

    def test_um_envio_por_edicao_e_todas_as_normas_apontam_para_ele(self):
        cliente = Cliente()
        self.ligar(cliente)

        a, b = self.gravar_duas()

        self.assertEqual("leis-abertas-pr-diarios-2026", cliente.enviados[0][0])
        self.assertEqual(1, len(cliente.enviados))
        copias = {linha for md in (a, b) for linha in md.read_text().splitlines() if linha.startswith("arquivo_copia")}
        self.assertEqual(1, len(copias))
        campos = chaves(a)
        inicio = campos.index("fonte")
        self.assertEqual(["fonte", "arquivo_sha256", "arquivo_bytes", "arquivo_copia", "baixado_em"],
                         campos[inicio:])

    def test_edicao_com_duas_ufs_envia_uma_vez(self):
        cliente = Cliente()
        self.ligar(cliente)

        primeiro = municipal.campos_da_edicao("PR", dt.date(2026, 1, 2))

        self.assertEqual(primeiro, municipal.campos_da_edicao("SC", dt.date(2026, 1, 2)))
        self.assertEqual(1, len(cliente.enviados))

    def test_falha_conta_uma_vez_por_edicao_e_as_normas_sao_gravadas(self):
        arquivador = self.ligar(Cliente(falha=True))
        arquivador.falhas = self.pasta / "_falhas.jsonl"

        with redirect_stdout(io.StringIO()):
            normas = self.gravar_duas()

        self.assertEqual(2, len(normas))
        self.assertIn(f'arquivo_sha256: "{SHA}"', normas[1].read_text())
        self.assertEqual(1, len(arquivador.falhas.read_text().splitlines()))

    def test_desligado_nao_grava_campo(self):
        a, _ = self.gravar_duas()

        self.assertNotIn("arquivo_", a.read_text())


class Capitais(Base):
    def test_campos_depois_da_fonte_e_item_do_municipio(self):
        cliente = Cliente()
        self.ligar(cliente)
        item = {**capitais.CATALOGO[0], "codigo_ibge": "1", "municipio": "Lapa", "uf": "PR",
                "marcas_obrigatorias": []}
        fonte = self.pasta / "municipais/_fonte/capitais/lapa" / item["cache"]
        fonte.parent.mkdir(parents=True)
        fonte.write_bytes(PDF)
        indice = self.pasta / "municipais/_indice/ibge-municipios.json"
        indice.parent.mkdir(parents=True)
        indice.write_text(json.dumps(IBGE))

        with mock.patch.object(capitais, "RAIZ", self.pasta), mock.patch.object(capitais, "CATALOGO", [item]), \
                mock.patch.object(capitais, "documento_para_md", return_value=(CORPO, None)), \
                redirect_stdout(io.StringIO()):
            capitais.ColetorCapitaisDocumentos().coletar([])

        md = next(self.pasta.glob("municipais/PR/**/*.md"))
        campos = chaves(md)
        inicio = campos.index("fonte")
        self.assertEqual(["fonte", "arquivo_sha256", "arquivo_bytes", "arquivo_copia", "fonte_texto"],
                         campos[inicio:inicio + 5])
        self.assertEqual("leis-abertas-pr-lapa-lei-organica-1990", cliente.enviados[0][0])


class Organicas(Base):
    def test_campos_depois_da_fonte_e_item_do_municipio(self):
        cliente = Cliente()
        self.ligar(cliente)
        indice = self.pasta / "_indice/ibge-municipios.json"
        indice.parent.mkdir(parents=True)
        indice.write_text(json.dumps(IBGE))
        norma = {"id": 7, "tipo": 1, "numero": 2, "ano": 1990, "data": "1990-04-04", "__str__": "Lei Orgânica",
                 "texto_integral": "https://h/a.pdf"}

        def pagina(*resultados):
            return {"results": list(resultados), "pagination": {"total_entries": len(resultados)}}

        def get(url, **_):
            if url.endswith(".pdf"):
                return 200, PDF, ""
            if "casalegislativa" in url:
                corpo = {"results": [{"municipio": "Lapa", "uf": "PR"}]}
            elif "tiponormajuridica" in url:
                corpo = pagina({"id": 1, "descricao": "Lei Orgânica"})
            else:
                corpo = pagina(norma)
            return 200, json.dumps(corpo).encode(), ""

        rede = mock.Mock(get=get)
        with mock.patch.object(organicas, "RAIZ", self.pasta), \
                mock.patch.object(organicas, "rede_host", return_value=rede), \
                mock.patch.object(organicas, "documento_para_md", return_value=(CORPO, None)), \
                redirect_stdout(io.StringIO()):
            self.assertFalse(organicas.executar([("Lapa", "PR", "h")]))

        campos = chaves(next(self.pasta.glob("PR/**/*.md")))
        inicio = campos.index("fonte")
        self.assertEqual(["fonte", "arquivo_sha256", "arquivo_bytes", "arquivo_copia", "fonte_texto"],
                         campos[inicio:inicio + 5])
        self.assertEqual("leis-abertas-pr-lapa-lei-organica-1990", cliente.enviados[0][0])


if __name__ == "__main__":
    unittest.main()
