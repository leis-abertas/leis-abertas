"""Envia o original de uma norma ao Internet Archive durante a coleta e devolve os campos do cabeçalho.

Desligado por padrão: só `ativar()` liga o envio, e só com as chaves presentes. Quem chama é
`Coletor.rodar()`, `indice_camara_anos.py` e `materializar_textos_articulados_sapl.py`. Nunca liga numa
execução de testes, e importar um coletor não publica nada.
"""
import hashlib
import itertools
import json
import os
import re
import sys
import threading
import unicodedata
from pathlib import Path

import internet_archive_client as ia
import ritmo

PASTA_DOS_SCRIPTS = Path(__file__).resolve().parent
PREFIXO = "leis-abertas"
TAMANHO_DO_ITEM = 100
FOLGA_DO_SUFIXO = len("-p999")
ARQUIVOS_POR_ITEM = 500  # o Internet Archive recomenda não passar muito disso
FALHAS_SEGUIDAS_PARA_DESISTIR = 3
ASSINATURAS = ((b"%PDF", ".pdf"), (b"{\\rtf", ".rtf"), (b"\xd0\xcf\x11\xe0", ".doc"),
               (b"\x89PNG", ".png"), (b"\xff\xd8\xff", ".jpg"), (b"<", ".html"), (b"{", ".json"), (b"[", ".json"))
MARCAS_NO_ZIP = ((b"word/document.xml", ".docx"), (b"xl/workbook.xml", ".xlsx"), (b"opendocument.text", ".odt"))

_arquivador = None


def slug(texto):
    """Só o que um identificador de item aceita: ASCII minúsculo, números e hífen."""
    ascii_ = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_).strip("-")


def identificador(esfera, pasta, ano):
    """`leis-abertas-<uf|federal>-<pasta>-<ano>`, cortado com um hash quando passa do limite do item."""
    item = "-".join((PREFIXO, slug(esfera), slug(pasta), slug(str(ano or "")) or "sem-ano"))
    limite = TAMANHO_DO_ITEM - FOLGA_DO_SUFIXO
    if len(item) <= limite:
        return item
    resumo = hashlib.sha256(item.encode()).hexdigest()[:8]
    return f"{item[:limite - 9]}-{resumo}"


def extensao_do_conteudo(inicio, dados):
    """"" quando a assinatura não é conhecida. XML e ZIP precisam de um olhar além do começo."""
    if inicio.startswith(b"<?xml"):
        return ".html" if b"<html" in dados[:2000].lower() else ".xml"
    if inicio.startswith(b"PK"):
        return next((e for marca, e in MARCAS_NO_ZIP if marca in dados), ".zip")
    return next((e for assinatura, e in ASSINATURAS if inicio.startswith(assinatura)), "")


def partes(base):
    """`base`, `base-p2`, `base-p3`…: a parte seguinte só é usada quando as anteriores encheram."""
    yield base
    for numero in itertools.count(2):
        yield f"{base}-p{numero}"


def nome_remoto(nome, dados):
    """Extensão pelo conteúdo (o `_fonte/` chama PDF de .html.gz) e o hash, para nada se sobrescrever."""
    base = os.path.basename(nome).removesuffix(".gz")
    raiz, extensao = os.path.splitext(base)
    raiz = raiz.removesuffix(".html")
    inicio = dados.lstrip(b"\xef\xbb\xbf \t\r\n")[:8]
    extensao = extensao_do_conteudo(inicio, dados) or extensao
    return f"{raiz}-{hashlib.sha256(dados).hexdigest()[:8]}{extensao}"


class Arquivador:
    def __init__(self, cliente):
        self._cliente = cliente
        self._trava = threading.Lock()  # os coletores gravam em várias threads
        self._itens = {}
        self._donos = {}
        self._conta = None
        self._falhas_seguidas = 0
        self.falhas = None  # o _falhas.jsonl do coletor

    def campos(self, dados, esfera, pasta, ano, nome):
        url = self._copiar(dados, identificador(esfera, pasta, ano), nome_remoto(nome, dados))
        campos = [("arquivo_sha256", hashlib.sha256(dados).hexdigest()), ("arquivo_bytes", len(dados))]
        return campos + ([("arquivo_copia", url)] if url else [])

    def _copiar(self, dados, base, nome):
        """URL da cópia, ou None se o envio falhou: a norma é gravada de qualquer jeito."""
        with self._trava:
            if self._falhas_seguidas >= FALHAS_SEGUIDAS_PARA_DESISTIR:
                self._registrar(base, nome, "envio desligado após falhas seguidas")
                return None
            item = base
            try:
                item, remoto = self._procurar(dados, base, nome)
                if not remoto:
                    item = next(p for p in partes(base) if len(self._arquivos_de(p)) < ARQUIVOS_POR_ITEM)
                    if self._arquivos_de(item) and self._de_outra_conta(item):  # não é falha: não conta para desistir
                        self._registrar(item, nome, "item de outra conta")
                        return None
                    self._cliente.enviar(dados, item, nome, {"title": item, "mediatype": "texts"})
                    self._arquivos_de(item).add((nome, str(len(dados)), hashlib.md5(dados).hexdigest()))
                    remoto = nome
                url = self._cliente.url_publica(item, remoto)
            except (ia.ErroInternetArchive, ValueError) as e:
                self._falhas_seguidas += 1
                self._registrar(item, nome, str(e)[:300])
                return None
            self._falhas_seguidas = 0
            return url

    def _procurar(self, dados, base, nome):
        """(item, nome de lá) de um arquivo com o mesmo conteúdo, com qualquer nome, ou (base, None)."""
        conteudo = (str(len(dados)), hashlib.md5(dados).hexdigest())
        for item in partes(base):
            arquivos = self._arquivos_de(item)
            iguais = sorted(n for n, tamanho, md5 in arquivos if (tamanho, md5) == conteudo)
            if iguais:
                return item, nome if nome in iguais else iguais[0]
            if not arquivos:
                return base, None

    def _de_outra_conta(self, item):
        """Só o dono escreve no item; sem dono informado (ingestão pendente), tenta o envio."""
        if item not in self._donos:
            self._donos[item] = self._cliente.dono(item)
        if not self._donos[item]:
            return False
        self._conta = self._conta or self._cliente.conta()
        return self._donos[item] != self._conta

    def _arquivos_de(self, item):
        """O que o item já tem: consultado uma vez por execução e atualizado a cada envio."""
        if item not in self._itens:
            self._itens[item] = self._cliente.listar(item)
        return self._itens[item]

    def _registrar(self, item, nome, motivo):
        print(f"[sem cópia] {item}/{nome}: {motivo}", file=sys.stderr, flush=True)
        if self.falhas:
            linha = {"status": "sem_copia", "item": item, "arquivo": nome, "erro": motivo}
            with open(self.falhas, "a", encoding="utf-8") as f:
                f.write(json.dumps(linha, ensure_ascii=False) + "\n")


def _programa_de_coleta():
    """Só um script de `scripts/` publica; um executor de testes (unittest, pytest, IDE) mora fora dele."""
    programa = getattr(sys.modules.get("__main__"), "__file__", None)
    if not programa:  # REPL e `python -c`: um caminho vazio seria a pasta atual
        return False
    arquivo = Path(programa)
    return arquivo.resolve().is_relative_to(PASTA_DOS_SCRIPTS) and not arquivo.name.startswith("test_")


def ativar():
    """Liga o envio nesta execução, se houver chaves. Devolve se ligou."""
    global _arquivador
    if not _programa_de_coleta():  # um teste que rode um coletor não pode publicar
        return False
    try:
        credenciais = ia.carregar_credenciais()
    except ia.ErroInternetArchive:
        print("[aviso] sem as chaves do Internet Archive: os originais não serão enviados", file=sys.stderr, flush=True)
        return False
    _arquivador = Arquivador(ia.InternetArchiveClient(credenciais, abrir=ritmo.criar_opener().open))
    print("[aviso] os originais serão publicados no Internet Archive", file=sys.stderr, flush=True)
    return True


def registrar_falhas_em(caminho):
    if _arquivador:
        _arquivador.falhas = str(caminho)


def preservar(anteriores, dados):
    """Sem rede: os campos `arquivo_*` de um .md anterior do mesmo original, ou nenhum."""
    sha = hashlib.sha256(dados).hexdigest()
    for texto in anteriores:
        cabecalho = texto.split("\n---\n", 1)[0]
        valores = dict(re.findall(r'(?m)^(arquivo_(?:sha256|bytes|copia)): "?([^"\n]*)"?$', cabecalho))
        if valores.get("arquivo_sha256") == sha:
            copia = valores.get("arquivo_copia")
            return [("arquivo_sha256", sha), ("arquivo_bytes", len(dados))] + ([("arquivo_copia", copia)] if copia else [])
    return []


def url_da_copia(dados, normas, uf, ano, nome):
    """URL da cópia do PDF de uma edição: a que uma das normas já cita, sem rede, ou a do envio; senão, None."""
    citadas = (dict(preservar([texto], dados)).get("arquivo_copia") for texto in normas)
    url = next(filter(None, citadas), None)
    if not url and uf:
        url = dict(campos(dados, uf, "diarios", ano, nome)).get("arquivo_copia")
    if not url:
        print(f"[aviso] sem cópia do PDF no Internet Archive: {nome}", file=sys.stderr, flush=True)
    return url


def campos(dados, esfera, pasta, ano, nome):
    """Os campos `arquivo_*` do cabeçalho; nenhum quando o envio está desligado."""
    if not _arquivador or not dados:
        return []
    return _arquivador.campos(dados, esfera, pasta, ano, nome)
