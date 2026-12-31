import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from coletar_limites_de_requisicao import (  # noqa: E402
    ARQUIVO, atualizar, cabecalhos_de_limite, pendentes, regras_para, separar_resposta,
)

ROBOTS = "User-agent: ruim\nDisallow: /\n\nUser-agent: outro\nUser-agent: *\nCrawl-delay: 60 # s\nDisallow: /x/\n"
SITE = {"grupo": "g", "intervalo_proposto_s": 1}


class Intervalos(unittest.TestCase):
    def test_usa_grupo_geral_e_ignora_outros_robos(self):
        regras = regras_para(ROBOTS)
        self.assertEqual((regras["intervalo"], regras["proibidas"]), (60.0, ["/x/"]))

    def test_request_rate_horario_e_allow(self):
        s = atualizar(SITE, 200, "User-agent: *\nRequest-rate: 1/5 # x\nVisit-time: 0400-0645\n"
                                 "Allow: /api/\nDisallow: /\n", {}, "2026-12-30")
        self.assertEqual((s["intervalo_s"], s["horario_utc"], s["pastas_permitidas"], s["pastas_proibidas"]),
                         (5.0, "0400-0645", ["/api/"], ["/"]))

    def test_publicado_prevalece_sobre_proposto(self):
        s = atualizar(SITE, 200, ROBOTS, {}, "2026-12-30")
        self.assertEqual((s["intervalo_s"], s["origem"]), (60.0, "robots.txt"))

    def test_pagina_html_nao_e_robots(self):
        s = atualizar(SITE, 200, "<html>erro</html>", {}, "2026-12-30")
        self.assertEqual((s["robots"], s["intervalo_s"], s["origem"]), ("sem robots.txt", 1, "proposto"))

    def test_falha_preserva_leitura_anterior(self):
        antes = atualizar(SITE, 200, ROBOTS, {"retry-after": "30"}, "2026-12-30")
        for codigo in (0, 403, 503):
            with self.subTest(codigo=codigo):
                depois = atualizar(antes, codigo, "", {}, "2026-12-31")
                self.assertEqual({**depois, "robots": "", "conferido_em": ""},
                                 {**antes, "robots": "", "conferido_em": ""})

    def test_falha_acrescenta_cabecalhos_sem_apagar_os_anteriores(self):
        antes = atualizar(SITE, 200, ROBOTS, {"x-ratelimit-limit": "60"}, "2026-12-30")
        depois = atualizar(antes, 429, "", {"retry-after": "5"}, "2026-12-31")
        self.assertEqual(depois["cabecalhos_de_limite"], {"x-ratelimit-limit": "60", "retry-after": "5"})

    def test_leitura_concluida_substitui_cabecalhos(self):
        antes = atualizar(SITE, 200, ROBOTS, {"retry-after": "30"}, "2026-12-30")
        self.assertNotIn("cabecalhos_de_limite", atualizar(antes, 200, ROBOTS, {}, "2026-12-31"))

    def test_crawl_delay_zero_usa_o_proposto(self):
        s = atualizar(SITE, 200, "User-agent: *\nCrawl-delay: 0\n", {}, "2026-12-30")
        self.assertEqual((s["intervalo_publicado_s"], s["intervalo_s"]), (None, 1))

    def test_request_rate_com_horario(self):
        self.assertEqual(regras_para("User-agent: *\nRequest-rate: 1/10s 0800-1200\n")["intervalo"], 10.0)

    def test_aceita_bom_e_cabecalhos_so_com_lf(self):
        cabecalhos, corpo = separar_resposta("HTTP/1.1 200 OK\nRetry-After: 5\n\n\ufeff" + ROBOTS)
        self.assertEqual((cabecalhos, corpo), ({"retry-after": "5"}, ROBOTS))

    def test_pendentes_sao_os_sem_leitura_ou_com_falha(self):
        sites = {"novo": {}, "falhou": {"robots": "HTTP 403"}, "lido": {"robots": "lido"},
                 "sem": {"robots": "sem robots.txt"}}
        self.assertEqual(pendentes(sites), ["novo", "falhou"])

    def test_guarda_cabecalhos_de_limite_da_ultima_resposta(self):
        bruto = ("HTTP/1.1 301 Moved\r\nRetry-After: 9\r\n\r\n"
                 "HTTP/2 200 \r\nRetry-After: 30\r\nX-RateLimit-Limit: 60\r\nDate: x\r\n\r\nUser-agent: *\n")
        cabecalhos, corpo = separar_resposta(bruto)
        limites = cabecalhos_de_limite(cabecalhos)
        self.assertEqual((limites, corpo), ({"retry-after": "30", "x-ratelimit-limit": "60"}, "User-agent: *\n"))
        s = atualizar(SITE, 200, corpo, limites, "2026-12-30")
        self.assertEqual((s["cabecalhos_de_limite"], s["intervalo_s"]), (limites, 1))


class ArquivoDeIntervalos(unittest.TestCase):
    def setUp(self):
        with open(ARQUIVO, encoding="utf-8") as f:
            self.dados = json.load(f)

    def test_intervalos_sao_positivos(self):
        entradas = [*self.dados["sites"].values(), *self.dados["servidores"].values()]
        self.assertGreater(min([self.dados["intervalo_padrao_s"], *(e["intervalo_s"] for e in entradas)]), 0)

    def test_todo_servidor_citado_existe(self):
        citados = {s["servidor"] for s in self.dados["sites"].values() if "servidor" in s}
        self.assertEqual(citados, set(self.dados["servidores"]))


if __name__ == "__main__":
    unittest.main()
