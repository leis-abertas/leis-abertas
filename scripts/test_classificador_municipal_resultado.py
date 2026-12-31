"""Registra o que a classificação produz para uma edição de exemplo; regras novas mudam o esperado."""
import contextlib
import datetime as dt
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import baixar_municipal as municipal
import reconciliar_diarios_municipais as reconciliar
from classificador_municipal import cabecalho_normativo_pendente

DADOS = Path(__file__).resolve().parent / "dados/classificador_municipal"
IBGE = [{"nome": "Lapa", "regiao-imediata": {"regiao-intermediaria": {"UF": {"sigla": "PR"}}}}]
VOLATEIS = ("sha256_", "baixado_em:")


PREFEITURA = "ESTADO DO PARANÁ\nPREFEITURA MUNICIPAL DA LAPA\n\n"
LEI = "LEI Nº {n}, DE 1 DE MARÇO DE 2025\nArt. 1º Texto.\n"


def ato(codigo, corpo):
    return f"{corpo}Código Identificador:{codigo}\n"


def extrator(texto):
    """Substitui a extração do PDF pelo texto dado, com impressões falsas."""
    def extrair_texto(pdf):
        municipal.EXTRACAO_ATUAL = dict.fromkeys(("sha256_pdf", "sha256_extrator", "sha256_texto"), "x")
        return texto
    return extrair_texto


def reconciliar_texto(pasta, texto, revisao=None, citacoes=()):
    """Uma edição pela reconciliação, sem rede; devolve o manifesto e a pasta dos candidatos."""
    indice = pasta / "municipais/_indice/ibge-municipios.json"
    indice.parent.mkdir(parents=True)
    indice.write_text(json.dumps(IBGE))
    (pasta / "edicao.pdf").write_bytes(b"%PDF")
    with mock.patch.object(municipal, "texto_do_pdf", extrator(texto)), \
            mock.patch.multiple(municipal, RAIZ=municipal.RAIZ, EXTRACAO_ATUAL={}, MUNICIPIOS={}):
        dados, manifesto = reconciliar.preparar(pasta / "edicao.pdf", "https://exemplo/d", "2025-06-01", pasta,
                                                pasta / "saida", revisao=revisao, citacoes_confirmadas=citacoes)
    return dados, manifesto.parent


def coletar(pasta, texto):
    """Uma edição pelo coletor, sem rede; devolve os arquivos gravados e as falhas registradas."""
    pdf = pasta / "_fonte/assoc/2025-06-01.pdf"
    pdf.parent.mkdir(parents=True, exist_ok=True)
    pdf.write_bytes(b"%PDF")

    edicao = ("https://exemplo/d", dt.date(2025, 6, 1), "")
    falsos = dict(RAIZ=str(pasta), MUNICIPIOS={"PR": {"lapa": "LAPA"}}, EXTRACAO_ATUAL={},
                  texto_do_pdf=extrator(texto), associacoes=lambda limite: [("assoc", "url")],
                  edicoes_historicas=lambda *a: [edicao], exigir_link_municipal=lambda uf: None,
                  verificar_edicao_reconciliada=lambda link: None)
    with mock.patch.multiple(municipal, **falsos), mock.patch.object(sys, "argv", ["x"]), \
            mock.patch.object(municipal.ritmo, "registrar_paradas_em"), \
            contextlib.redirect_stdout(io.StringIO()) as saida:
        try:
            municipal.main()
        except SystemExit:
            pass
    # edição com ato em falha é parcial: o fila_municipal.py não pode dar o período por completo
    assert ("FIM PARCIAL" in saida.getvalue()) == ((pasta / "_falhas.jsonl").stat().st_size > 0), saida.getvalue()
    registros = [json.loads(linha) for linha in (pasta / "_falhas.jsonl").read_text().splitlines()]
    return sorted(md.name for md in pasta.glob("PR/**/*.md")), [r.get("erro") for r in registros]


def resumir(dados, trabalho):
    normas = {str(md.relative_to(trabalho)): [linha for linha in md.read_text().split("\n")
                                              if not linha.startswith(VOLATEIS)]
              for md in sorted(trabalho.glob("municipais/*/*/**/*.md"))}
    referencias = []
    for referencia in dados["referencias_parciais"]:
        conteudo = json.loads(Path(referencia["arquivo"]).read_text())
        referencias.append({chave: conteudo[chave] for chave in
                            ("codigo_identificador", "uf", "municipio", "titulo", "tipo", "numero",
                             "cobertura", "texto", "vinculos_mesma_edicao")})
    return {"normas": normas, "referencias": referencias, "falhas": dados["falhas"],
            "atos_no_pdf": dados["atos_no_pdf"]}


class ResultadoDaClassificacao(unittest.TestCase):
    maxDiff = None

    def test_resultado_da_edicao_de_exemplo(self):
        with tempfile.TemporaryDirectory() as tmp:
            texto = (DADOS / "edicao.txt").read_text(encoding="utf-8")
            obtido = resumir(*reconciliar_texto(Path(tmp).resolve(), texto))

        esperado = json.loads((DADOS / "esperado.json").read_text(encoding="utf-8"))
        self.assertEqual(esperado, obtido)

    def test_codigo_repetido_e_uf_trocada_sem_municipio(self):
        texto = (ato("B1", PREFEITURA + LEI.format(n=1)) + ato("B1", LEI.format(n=2))
                 + ato("B2", "ESTADO DE SANTA CATARINA\n" + LEI.format(n=3)))
        with tempfile.TemporaryDirectory() as tmp:
            falhas = reconciliar_texto(Path(tmp).resolve(), texto)[0]["falhas"]

        self.assertEqual([{"codigo": "B1", "erro": "código repetido na mesma edição; exige revisão"},
                          {"codigo": "B2", "erro": "município sem correspondência exata no cadastro IBGE da UF"}],
                         falhas)

    def test_cabecalho_pendente_e_aceito_pela_revisao(self):
        bloco = "Art. 1º Texto.\nLEI Nº 8 que trata de assunto citado,\n"
        with tempfile.TemporaryDirectory() as tmp:
            sem_revisao = reconciliar_texto(Path(tmp).resolve(), ato("C1", bloco))[0]
        with tempfile.TemporaryDirectory() as tmp:
            revisao = Path(tmp) / "revisao.json"
            revisao.write_text(json.dumps({"alertas": [{
                "fonte": "https://exemplo/d", "codigo": "C1", "confirmar_alerta_cabecalho": True,
                "sha256_bloco": hashlib.sha256(bloco.encode()).hexdigest()}]}))
            com_revisao = reconciliar_texto(Path(tmp).resolve(), ato("C1", bloco), revisao, ["C1"])[0]

        self.assertEqual([{"codigo": "C1", "erro": "cabeçalho normativo não reconhecido; revisão obrigatória",
                           "cabecalho": "LEI Nº 8 que trata de assunto citado,",
                           "sha256_bloco": hashlib.sha256(bloco.encode()).hexdigest()}], sem_revisao["falhas"])
        self.assertEqual([], com_revisao["falhas"])

    def test_cabecalho_pendente_em_qualquer_posicao_do_ato(self):
        for antes in ("", "Art. 1º x\n", "\n", "Art. 1º x\n\n", "\n\f"):
            with self.subTest(antes=antes):
                self.assertEqual("LEI Nº 8 citada,", cabecalho_normativo_pendente(antes + "LEI Nº 8 citada,"))
        self.assertEqual("", cabecalho_normativo_pendente("\nArt. 1º Texto.\n"))

    def test_citacao_quebrada_na_linha_nao_e_cabecalho_pendente(self):
        casos = (
            "nte a aplicação das penalidades cabíveis, nos termos da\nLei nº 14.133/2021 e demais disposições.\n",
            "CONSIDERANDO que a servidora foi nomeada por meio do\nDecreto nº 7.778/GP/2023, de 31 de outubro;\n",
            "Fundamentação legal: Inciso II, Art.75,\nLei 14.133/2021.\n",
        )
        for bloco in casos:
            with self.subTest(bloco=bloco):
                self.assertEqual("", cabecalho_normativo_pendente(bloco))

    def test_titulo_que_nao_continua_frase_segue_pendente(self):
        antes_do_titulo = (
            "serviços e compras.\n",
            "nos termos da\n\n",
            "nos termos da\n\f\n",
            "Maria da Silva\nSecretária Municipal\n",
            "PREFEITURA MUNICIPAL DE TERRA NOVA\n",
            "SECRETARIA DE\n",
            "ANEXO E\n",
            "JOÃO DA SILVA,\n",
            "Prefeito Municipal,\n",
            "GABINETE DO PREFEITO,\n",
            "Faço saber que a Câmara aprovou e eu sanciono a\n",
        )
        for antes in antes_do_titulo:
            with self.subTest(antes=antes):
                self.assertEqual("LEI Nº 8 citada,", cabecalho_normativo_pendente(antes + "LEI Nº 8 citada,"))

    def test_titulo_depois_de_uma_citacao_segue_pendente(self):
        bloco = "nos termos da\nLei nº 14.133/2021.\nDECRETO Nº 9\n"

        self.assertEqual("DECRETO Nº 9", cabecalho_normativo_pendente(bloco))

    def test_coletor_registra_o_ato_com_erro_e_grava_os_demais(self):
        casos = {
            "Art. 1º Texto.\nLEI Nº 8 citada,\n":
                "cabeçalho normativo não reconhecido, código D2: LEI Nº 8 citada,",
            "ESTADO DE SANTA CATARINA\n" + LEI.format(n=2):
                "município sem correspondência exata no cadastro IBGE da UF",
            "\nLEI Nº 8 citada,\n":
                "cabeçalho normativo não reconhecido, código D2: LEI Nº 8 citada,",
            "RESOLUÇÃO Nº 7 – CMAS\nArt. 1º Sem ano.\n":
                "ano da norma não determinado na epígrafe; exige revisão da assinatura",
        }
        for bloco, erro in casos.items():
            texto = ato("D1", PREFEITURA + LEI.format(n=1)) + ato("D2", bloco) + ato("D3", PREFEITURA + LEI.format(n=3))
            with self.subTest(erro=erro), tempfile.TemporaryDirectory() as tmp:
                gravados, erros = coletar(Path(tmp).resolve(), texto)

                self.assertEqual(["lei-ordinaria-1-2025-d1.md", "lei-ordinaria-3-2025-d3.md"], gravados)
                self.assertEqual([erro], erros)

    def test_segunda_coleta_nao_repete_a_falha(self):
        texto = (ato("D1", PREFEITURA + LEI.format(n=1)) + ato("D2", "\nLEI Nº 8 citada,\n")
                 + ato("D3", LEI.format(n=3)))
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp).resolve()
            primeira = coletar(pasta, texto)
            segunda = coletar(pasta, texto)
            registro = json.loads((pasta / "_falhas.jsonl").read_text())

        self.assertEqual(primeira, segunda)
        self.assertEqual({"assoc": "assoc", "fonte": "https://exemplo/d", "codigo": "D2",
                          "erro": "cabeçalho normativo não reconhecido, código D2: LEI Nº 8 citada,"}, registro)

    def test_coletor_recusa_norma_sem_cabecalho_municipal(self):
        with tempfile.TemporaryDirectory() as tmp:
            gravados, erros = coletar(Path(tmp).resolve(), ato("E1", LEI.format(n=1)))

        self.assertEqual(([], ["norma sem cabeçalho municipal confirmado, código E1"]), (gravados, erros))


if __name__ == "__main__":
    unittest.main()
