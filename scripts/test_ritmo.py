"""Ritmo das requisições (issue #7): relógio simulado, sem rede e sem espera real."""
import calendar
import contextlib
import email.message
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import urllib.request
import urllib.response
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import comum  # noqa: E402
import fila_organicas_sapl as fila  # noqa: E402
import ritmo  # noqa: E402

INICIO = calendar.timegm((2027, 1, 10, 5, 0, 0))  # 05:00 UTC
JSON = {
    "intervalo_padrao_s": 1,
    "servidores": {"interlegis": {"intervalo_s": 0.5}},
    "sites": {
        "lento.leg.br": {"intervalo_s": 60},
        "rapido.leg.br": {"intervalo_s": 0.25},
        "a.leg.br": {"intervalo_s": 1, "servidor": "interlegis"},
        "b.leg.br": {"intervalo_s": 1, "servidor": "interlegis"},
        "porta.leg.br:8443": {"intervalo_s": 7},
        "fechado.gov.br": {"intervalo_s": 1, "pastas_proibidas": ["/", "*.pdf"], "pastas_permitidas": ["/api/", "*.html"]},
        "autorizado.gov.br": {"intervalo_s": 1, "pastas_proibidas": ["/"], "autorizacao": {"motivo": "x", "data": "2027-01-01"}},
        "parcial.gov.br": {"intervalo_s": 1, "pastas_proibidas": ["/admin"]},
        "noturno.gov.br": {"intervalo_s": 1, "horario_utc": "0400-0645"},
    },
}


class Relogio:
    def __init__(self):
        self.agora = INICIO

    def time(self):
        return self.agora

    def sleep(self, segundos):
        self.agora += segundos

    gmtime = staticmethod(__import__("time").gmtime)
    strftime = staticmethod(__import__("time").strftime)


class Servidor(urllib.request.HTTPHandler):
    """Responde sem rede. `respostas` é {url: (status, cabeçalhos)}; o resto é 200."""

    def __init__(self, relogio, respostas=None):
        super().__init__()
        self.relogio, self.respostas, self.pedidos = relogio, respostas or {}, []

    def http_open(self, req):
        self.pedidos.append((req.full_url, self.relogio.agora - INICIO))
        status, cabecalhos = self.respostas.get(req.full_url, (200, {}))
        headers = email.message.Message()
        for nome, valor in cabecalhos.items():
            headers[nome] = valor
        resposta = urllib.response.addinfourl(io.BytesIO(b""), headers, req.full_url, status)
        resposta.msg = str(status)
        return resposta


class BaseRitmo(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.relogio = Relogio()
        self.erros = io.StringIO()
        for alvo in (mock.patch.object(ritmo, "time", self.relogio),
                     mock.patch.object(ritmo, "ESTADO", os.path.join(pasta.name, "ritmo.json")),
                     mock.patch.object(ritmo, "_carregar", lambda: JSON),
                     mock.patch.object(ritmo, "_avisos", set()),
                     mock.patch.object(ritmo, "_falhas", None),
                     mock.patch.object(ritmo, "_intervalo_minimo", 0.0),
                     contextlib.redirect_stderr(self.erros)):
            alvo.__enter__()
            self.addCleanup(alvo.__exit__, None, None, None)

    def momentos(self, *urls):
        """Segundo em que cada requisição saiu, desde o início do teste."""
        saidas = []
        for url in urls:
            ritmo.esperar(url)
            saidas.append(self.relogio.agora - INICIO)
        return saidas


class IntervaloTest(BaseRitmo):
    def test_espera_o_intervalo_do_site(self):
        url = "https://lento.leg.br/x"
        self.assertEqual(self.momentos(url, url, url), [0, 60, 120])

    def test_um_site_nao_atrasa_o_outro(self):
        self.assertEqual(self.momentos("https://lento.leg.br", "https://rapido.leg.br"), [0, 0])

    def test_porta_diferente_da_padrao_e_outro_site(self):
        url = "https://porta.leg.br:8443/x"
        self.assertEqual(self.momentos(url, url), [0, 7])
        self.assertEqual(ritmo._endereco("https://Lento.leg.br:443/x"), "lento.leg.br")

    def test_interlegis_limita_a_soma_das_camaras(self):
        self.assertEqual(self.momentos("https://a.leg.br", "https://b.leg.br", "https://a.leg.br"), [0, 0.5, 1])

    def test_rps_so_deixa_mais_lento(self):
        ritmo.definir_rps(4)
        self.assertEqual(self.momentos("https://lento.leg.br", "https://lento.leg.br"), [0, 60])
        ritmo.definir_rps(0.1)
        self.assertEqual(self.momentos("https://rapido.leg.br", "https://rapido.leg.br"), [60, 70])

    def test_rps_precisa_ser_positivo(self):
        for invalido in ("0", "-1", "nan"):
            with self.assertRaises(ValueError):
                ritmo.taxa(invalido)

    def test_site_fora_da_lista_usa_o_padrao_e_avisa_uma_vez(self):
        url = "https://novo.leg.br"
        self.assertEqual(self.momentos(url, url), [0, 1])
        self.assertEqual(self.erros.getvalue().count("novo.leg.br"), 1)

    def test_site_recem_adicionado_usa_o_intervalo_proposto(self):
        sites = {**JSON["sites"], "recente.leg.br": {"grupo": "municipal", "intervalo_proposto_s": 3}}
        with mock.patch.object(ritmo, "_carregar", lambda: {**JSON, "sites": sites}):
            self.assertEqual(self.momentos("https://recente.leg.br", "https://recente.leg.br"), [0, 3])

    def test_sapl_fora_da_lista_entra_na_soma_do_interlegis(self):
        self.assertEqual(self.momentos("https://sapl.x.sp.leg.br", "https://sapl.y.sp.leg.br"), [0, 0.5])

    def test_outro_processo_enxerga_a_vez_reservada(self):
        codigo = ("import sys; sys.path.insert(0, sys.argv[1]); import ritmo; ritmo.ESTADO = sys.argv[2]; "
                  "ritmo.esperar('https://sapl.al.pb.leg.br')")
        subprocess.run([sys.executable, "-I", "-c", codigo, str(AQUI), ritmo.ESTADO], check=True)
        with ritmo._proximos() as proximos:
            self.assertIn("sapl.al.pb.leg.br", proximos)

    def test_threads_nao_saem_juntas(self):
        url = "https://lento.leg.br"
        with ThreadPoolExecutor(4) as pool:
            saidas = []
            list(pool.map(lambda _: (ritmo.esperar(url), saidas.append(self.relogio.agora)), range(4)))
        self.assertGreaterEqual(self.relogio.agora - INICIO, 180)


class PermissaoTest(BaseRitmo):
    def test_site_que_proibe_robos_para_o_coletor(self):
        for caminho in ("/pagina", "/dados/lei.pdf"):
            with self.assertRaises(SystemExit) as parada:
                ritmo.esperar("https://fechado.gov.br" + caminho)
            self.assertEqual(parada.exception.code, ritmo.CODIGO_PARADA)
        self.assertIn("autorizacao", self.erros.getvalue())

    def test_regra_mais_longa_libera_o_caminho(self):
        ritmo.esperar("https://fechado.gov.br/api/v2/leis")
        ritmo.esperar("https://fechado.gov.br/norma.html")

    def test_autorizacao_libera_o_site(self):
        ritmo.esperar("https://autorizado.gov.br/pagina")

    def test_proibicao_parcial_nao_para(self):
        ritmo.esperar("https://parcial.gov.br/admin")

    def test_fora_do_horario_para(self):
        ritmo.esperar("https://noturno.gov.br")
        self.relogio.agora = INICIO + 2 * 3600  # 07:00 UTC
        with self.assertRaises(ritmo.AcessoNaoPermitido):
            ritmo.esperar("https://noturno.gov.br")

    def test_horario_que_atravessa_a_meia_noite(self):
        self.assertFalse(ritmo._fora_do_horario("2200-0600"))  # são 05:00
        self.assertTrue(ritmo._fora_do_horario("2200-0400"))

    def test_parada_fica_registrada_uma_vez_no_falhas(self):
        with tempfile.TemporaryDirectory() as pasta:
            falhas = os.path.join(pasta, "XX", "_falhas.jsonl")
            ritmo.registrar_paradas_em(falhas)
            for _ in range(3):
                with self.assertRaises(ritmo.AcessoNaoPermitido) as parada:
                    ritmo.esperar("https://fechado.gov.br/a")
            linhas = Path(falhas).read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(linhas), 1)
        self.assertEqual(json.loads(linhas[0])["erro"], str(parada.exception))

    def test_parada_nao_e_engolida_e_cancela_a_fila_do_coletor(self):
        feitos = []

        def processar(url):
            ritmo.esperar(url)
            feitos.append(url)
            return "ok", None

        with tempfile.TemporaryDirectory() as raiz, mock.patch.object(comum, "RAIZ_ESTADUAIS", raiz), \
                contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
            comum.executar("XX", ["https://fechado.gov.br/a"] * 20, processar, workers=1)
        self.assertEqual(feitos, [])


class RequisicaoTest(BaseRitmo):
    """As requisições passam pelo urllib de verdade; só o transporte é simulado."""

    def abrir(self, servidor, url):
        try:
            ritmo.criar_opener(servidor).open(url)
        except urllib.error.HTTPError:
            pass

    def test_retry_after_em_segundos_e_nova_tentativa(self):
        servidor = Servidor(self.relogio, {"http://rapido.leg.br/": (429, {"Retry-After": "30"})})
        self.abrir(servidor, "http://rapido.leg.br/")
        self.abrir(servidor, "http://rapido.leg.br/")
        self.assertEqual([quando for _, quando in servidor.pedidos], [0, 30])

    def test_retry_after_em_data_http(self):
        servidor = Servidor(self.relogio, {"http://rapido.leg.br/": (503, {"Retry-After": "Sun, 10 Jan 2027 05:01:00 GMT"})})
        self.abrir(servidor, "http://rapido.leg.br/")
        self.assertEqual(self.momentos("http://rapido.leg.br/"), [60])

    def test_retry_after_curto_nao_encurta_o_intervalo(self):
        servidor = Servidor(self.relogio, {"http://lento.leg.br/": (503, {"Retry-After": "5"})})
        self.abrir(servidor, "http://lento.leg.br/")
        self.assertEqual(self.momentos("http://lento.leg.br/"), [60])

    def test_redirecionamento_respeita_o_site_de_destino(self):
        self.momentos("http://lento.leg.br/antes")
        servidor = Servidor(self.relogio, {"http://rapido.leg.br/": (302, {"Location": "http://lento.leg.br/depois"})})
        self.abrir(servidor, "http://rapido.leg.br/")
        self.assertEqual(servidor.pedidos, [("http://rapido.leg.br/", 0), ("http://lento.leg.br/depois", 60)])

    def test_urlopen_passa_pelo_ritmo(self):
        self.assertTrue(any(isinstance(h, ritmo.Ritmo) for h in urllib.request._opener.handlers))


class FilaOrganicasTest(unittest.TestCase):
    """Um host parado fica sem registro, para a próxima rodada, e a fila sai com erro."""

    def test_host_parado_nao_conta_como_tentado(self):
        for trabalhadores in ("1", "2"):
            with self.subTest(trabalhadores=trabalhadores), tempfile.TemporaryDirectory() as raiz:
                pasta = Path(raiz) / "municipais/_indice/organicas-sapl"
                (pasta / "sigi").mkdir(parents=True)
                casa = {"url": "https://sapl.x.sp.leg.br", "codigo_ibge": 1, "municipio": "X"}
                (pasta / "sigi/catalogo.json").write_text(json.dumps({"candidatos_sapl": [casa]}))
                parado = subprocess.CompletedProcess([], ritmo.CODIGO_PARADA)
                with mock.patch.object(fila, "RAIZ", Path(raiz)), \
                        mock.patch.object(fila.subprocess, "run", return_value=parado), \
                        mock.patch.object(sys, "argv", ["fila", "--trabalhadores", trabalhadores]), \
                        contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(fila.main(), 1)
                self.assertEqual([f for f in pasta.glob("fila*.json")], [])


class TodosOsColetoresTest(unittest.TestCase):
    """Lotes já publicados (data, `privado`, snapshots) ficam de fora."""

    IGNORADOS = re.compile(r"privado|_20\d{6}|snapshots|^test_|^limites_de_requisicao")
    CONTROLADOS = re.compile(r"^\s*(?:import|from) (?:ritmo|comum|baixar_\w+)\b", re.M)

    def fontes(self):
        for caminho in AQUI.rglob("*.py"):
            relativo = caminho.relative_to(AQUI).as_posix()
            if relativo != "ritmo.py" and not self.IGNORADOS.search(relativo):
                yield relativo, caminho.read_text(encoding="utf-8")

    def test_quem_acessa_a_rede_passa_pelo_ritmo(self):
        for nome, texto in self.fontes():
            with self.subTest(nome):
                self.assertNotIn("build_opener(", texto, "use ritmo.criar_opener")
                self.assertNotRegex(texto, r"urlopen\([^)]*(context|cafile)=", "isso ignora o opener instalado")
                if "urlopen(" in texto:
                    self.assertRegex(texto, self.CONTROLADOS)

    def test_ritmo_nao_fica_repetido_nos_coletores(self):
        for nome, texto in self.fontes():
            with self.subTest(nome):
                self.assertNotRegex(texto, r"Rede\((?:rps=)?[\d.]", "o ritmo vem do intervalos.json")
                self.assertNotRegex(texto, r"""--rps["',\s]+[\d.]""", "o ritmo vem do intervalos.json")
                self.assertNotRegex(texto, r"""add_argument\(["']--rps["'][^)]*default=""", "o ritmo vem do intervalos.json")


if __name__ == "__main__":
    unittest.main()
