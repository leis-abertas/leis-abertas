"""Os caminhos das séries divididas, sem gravar normas do acervo nem acessar a internet."""
import datetime as dt
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent / "estados"))
import auditar  # noqa: E402
import baixar_dou  # noqa: E402
import baixar_jurisprudencia  # noqa: E402
import baixar_rfb  # noqa: E402
import comum  # noqa: E402
import corrigir_datas_invalidas  # noqa: E402
import dividir_pastas  # noqa: E402
import pastas  # noqa: E402
import reconverter  # noqa: E402
import sc  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent


def pasta_de(caminho):
    return Path(caminho).parent.relative_to(RAIZ).as_posix()


class Coletores(unittest.TestCase):
    def test_rfb_divide_por_mes_com_a_data_do_indice_ou_iso(self):
        for data in ("10/03/2014", "2014-03-10"):
            item = {"idAto": 1, "anoAto": 2014, "dataAto": data}
            self.assertEqual(pasta_de(baixar_rfb.caminho_do_texto(item)), "reguladores/rfb/2014/03")

    def test_rfb_sem_data(self):
        item = {"idAto": 1, "anoAto": 2014, "dataAto": ""}
        self.assertEqual(pasta_de(baixar_rfb.caminho_do_texto(item)), "reguladores/rfb/2014/sem-mes")
        with self.assertRaises(KeyError):
            baixar_rfb.caminho_do_texto({"idAto": 1, "anoAto": 2014})

    def test_rfb_recusa_mes_diferente_entre_indice_e_texto(self):
        item = {"idAto": 1, "anoAto": 2014, "dataAto": "10/03/2014"}
        caminho = baixar_rfb.caminho_do_texto(item)
        baixar_rfb.conferir_mes(item, {"epigrafe": {"dataAto": "2014-03-11"}}, caminho)
        with self.assertRaises(ValueError):
            baixar_rfb.conferir_mes(item, {"epigrafe": {"dataAto": "2014-04-10"}}, caminho)

    def test_dou(self):
        casos = [
            ("anvisa", "resolucoes", dt.date(2022, 1, 3), "anvisa/resolucoes/2022/01"),
            ("ms", "portarias", dt.date(2026, 5, 5), "ms/portarias/2026/05"),
            ("rfb", "portarias", dt.date(2024, 7, 1), "rfb/portarias/2024"),
            ("anvisa", "portarias", dt.date(2024, 7, 1), "anvisa/portarias/2024"),
        ]
        for orgao, tipo, publicacao, esperada in casos:
            caminho = baixar_dou.caminho_do_ato({"urlTitle": "ato-1"}, orgao, tipo, publicacao)
            self.assertEqual(pasta_de(caminho), "reguladores/" + esperada)

    def test_jurisprudencia(self):
        casos = [
            ("controle-concentrado", "adi", "999", "ADI", "controle-concentrado/adi/0000-0999"),
            ("controle-concentrado", "adi", "1000", "ADI", "controle-concentrado/adi/1000-1999"),
            ("controle-concentrado", "adpf", "54", "ADPF", "controle-concentrado/adpf"),
            ("controle-concentrado", "nova", "1", "NOVA", "controle-concentrado/nova"),
            ("sumulas-vinculantes", "sumula-vinculante", "10", "SV", "sumulas-vinculantes"),
        ]
        for pasta, prefixo, numero, tipo, esperada in casos:
            caminho = baixar_jurisprudencia.caminho_do_precedente("STF", pasta, prefixo, numero, tipo)
            self.assertEqual(pasta_de(caminho), "jurisprudencia/stf/" + esperada)

    def test_santa_catarina(self):
        casos = [
            ("decretos", "sem-ano", "3142", "decretos/sem-ano/3000-3999"),
            ("decretos", "sem-ano", "", "decretos/sem-ano/sem-numero"),
            ("decretos", "2001", "3142", "decretos/2001"),
            ("leis-ordinarias", "sem-ano", "3142", "leis-ordinarias/sem-ano"),
        ]
        for pasta, ano, numero, esperada in casos:
            md, fonte = sc.caminhos_da_norma(pasta, ano, "x", numero)
            self.assertEqual(pasta_de(md), "estaduais/SC/" + esperada)
            self.assertEqual(pasta_de(fonte), f"estaduais/SC/_fonte/{pasta}/{ano}")


class Regra(unittest.TestCase):
    def test_dado_nao_passado_da_erro(self):
        for chamada in (lambda: pastas.pasta("reguladores/rfb", 2014),
                        lambda: pastas.pasta(pastas.SC, "sem-ano"),
                        lambda: pastas.pasta(pastas.STF, tipo="ADI"),
                        lambda: pastas.pasta(pastas.STF, numero="1")):
            with self.assertRaises(ValueError):
                chamada()

    def test_numero_com_pontuacao_da_fonte(self):
        for numero, faixa in (("1.735", "1000-1999"), ("942.", "0000-0999"),
                              (".", "sem-numero"), ("31000", "31000-31999")):
            self.assertEqual(pastas.pasta(pastas.SC, "sem-ano", numero=numero),
                             f"estaduais/SC/decretos/sem-ano/{faixa}")

    def test_item_do_internet_archive_nao_muda_com_a_faixa(self):
        itens = []
        for pasta in ("decretos/sem-ano", "decretos/sem-ano/3000-3999"):
            md = os.path.join(comum.RAIZ_ESTADUAIS, "SC", pasta, "x.md")
            with mock.patch.object(comum.copia_original, "campos") as campos:
                comum.campos_da_copia(md, "x.html.gz", b"")
            itens.append(campos.call_args.args)
        self.assertEqual(itens[0], itens[1])
        self.assertEqual(itens[1][1:4], ("SC", "decretos", "sem-ano"))


class OutrosScripts(unittest.TestCase):
    def test_corrigir_datas_segue_a_regra(self):
        casos = [
            ("reguladores/rfb/2014/03/a.md", "2015", {"data": "2015-07-02"}, "reguladores/rfb/2015/07/a.md"),
            ("reguladores/rfb/2014/03/a.md", "2014", {"data": ""}, "reguladores/rfb/2014/sem-mes/a.md"),
            ("reguladores/ms/portarias/2026/05/a.md", "2025",
             {"data": "2025-01-01", "data_publicacao": "2026-05-05"}, "reguladores/ms/portarias/2026/05/a.md"),
            ("estaduais/SC/decretos/sem-ano/3000-3999/a.md", "2001", {}, "estaduais/SC/decretos/2001/a.md"),
            ("estaduais/CE/leis-ordinarias/2007/a.md", "2008", {}, "estaduais/CE/leis-ordinarias/2008/a.md"),
        ]
        for rel, ano, campos, esperado in casos:
            self.assertEqual(corrigir_datas_invalidas.caminho_corrigido(rel, ano, campos), esperado)

    def test_ano_da_pasta_com_subpasta(self):
        for caminho, ano in (("reguladores/rfb/2025/05/a.md", "2025"), ("federal/leis/1990/a.md", "1990"),
                             ("estaduais/SC/decretos/sem-ano/0000-0999/a.md", "sem-ano")):
            self.assertEqual(pastas.ano_da_pasta(caminho), ano)

    def test_reconverter_acha_o_decreto_na_faixa(self):
        casos = [("SC", "decretos/sem-ano", "dec-3142-sem-ano-id9", "decretos/sem-ano/3000-3999"),
                 ("SC", "decretos/sem-ano", "dec-sn-sem-ano-id9", "decretos/sem-ano/sem-numero"),
                 ("SC", "decretos/2001", "dec-1-2001-id9", "decretos/2001"),
                 ("MG", "decretos/sem-ano", "dec-1-sem-ano-id9", "decretos/sem-ano")]
        for uf, pasta, slug, esperada in casos:
            self.assertEqual(reconverter.caminho_do_md("base", uf, pasta, slug),
                             os.path.join("base", esperada, slug + ".md"))

    def test_auditar(self):
        campos = {"data_publicacao": "2022-01-03"}
        certo = "reguladores/anvisa/resolucoes/2022/01/a.md"
        self.assertEqual(auditar.erros_de_pasta(certo, campos), [])
        for errado in ("reguladores/anvisa/resolucoes/2022/a.md", "reguladores/anvisa/resolucoes/2021/12/a.md"):
            self.assertTrue(auditar.erros_de_pasta(errado, campos))
        self.assertEqual(auditar.erros_de_pasta("reguladores/rfb/portarias/2024/a.md", {}), [])
        for solto in ("reguladores/rfb/rfb-sijut-5.md", "reguladores/anvisa/resolucoes/a.md"):
            self.assertTrue(auditar.erros_de_pasta(solto, {}), solto)

    def test_mover_e_idempotente_e_nao_sobrescreve(self):
        cabecalho = '---\ndata: 2014-03-10\n---\n# x\n'
        with tempfile.TemporaryDirectory() as temporaria:
            raiz = Path(temporaria)
            antigo = raiz / "reguladores/rfb/2014/a.md"
            antigo.parent.mkdir(parents=True)
            antigo.write_text(cabecalho)
            novo = raiz / "reguladores/rfb/2014/03/a.md"
            self.assertEqual(dividir_pastas.main(True, raiz), 0)
            self.assertEqual(novo.read_text(), cabecalho)
            self.assertEqual(dividir_pastas.planejar(raiz), [])
            antigo.write_text(cabecalho)
            self.assertEqual(dividir_pastas.main(True, raiz), 1)
            self.assertTrue(antigo.exists())


if __name__ == "__main__":
    unittest.main()
