"""Cliente do envio direto ao Internet Archive (ias3, https://archive.org/developers/ias3.html).

Uso, com os bytes originais do documento (descomprima antes o que vier de `_fonte/*.gz`):

    cliente = InternetArchiveClient(carregar_credenciais())
    if not cliente.conferir(dados, item, nome):
        copia = cliente.enviar(dados, item, nome, {"title": "..."})

A ingestão é assíncrona: `conferir` pode dar False por um tempo depois do envio. Só apague o
original local depois que ele der True. O item é público, e os metadados só valem na criação dele.
"""
import dataclasses
import hashlib
import http.client
import json
import mimetypes
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

import ritmo

URL_ENVIO = "https://s3.us.archive.org"
URL_PUBLICA = "https://archive.org/download"
URL_METADADOS = "https://archive.org/metadata"
DOMINIO = "archive.org"
VARIAVEL_ACESSO = "INTERNET_ARCHIVE_S3_ACCESS_KEY"
VARIAVEL_SEGREDO = "INTERNET_ARCHIVE_S3_SECRET_KEY"
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARQUIVOS_ENV = (os.path.join(RAIZ, ".env"), os.path.join(os.path.dirname(RAIZ), ".env"))
TEMPO_LIMITE = 120
TENTATIVAS = 4
MAX_REDIRECIONAMENTOS = 5
ITEM_VALIDO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
METADADO_VALIDO = re.compile(r"[a-z][a-z0-9_-]*")
TEXTO_DE_CABECALHO = re.compile(r"[ -~]*")


class ErroInternetArchive(RuntimeError):
    """Falha no envio ou na consulta. A mensagem nunca leva as chaves."""


@dataclasses.dataclass(frozen=True)
class Credenciais:
    acesso: str
    segredo: str = dataclasses.field(repr=False)


@dataclasses.dataclass(frozen=True)
class Copia:
    """O que o cabeçalho de uma norma precisa para achar e provar o original."""

    url: str
    sha256: str
    bytes: int


def _ler_env(caminho):
    """{nome: valor} de um arquivo .env; vazio quando ele não existe."""
    try:
        with open(caminho, encoding="utf-8") as f:
            linhas = f.read().splitlines()
    except FileNotFoundError:
        return {}
    valores = {}
    for linha in linhas:
        nome, igual, valor = linha.strip().removeprefix("export ").partition("=")
        valor = valor.strip().strip("\"'")
        if igual and valor and not nome.startswith("#"):
            valores[nome.strip()] = valor
    return valores


def carregar_credenciais(ambiente=os.environ, arquivos=ARQUIVOS_ENV):
    """Lê as duas chaves do ambiente e, para o que faltar, dos .env (o primeiro vence)."""
    valores = {}
    for arquivo in reversed(arquivos):
        valores.update(_ler_env(arquivo))
    valores.update({nome: valor for nome, valor in ambiente.items() if valor.strip()})
    return Credenciais(_chave(valores, VARIAVEL_ACESSO), _chave(valores, VARIAVEL_SEGREDO))


def _chave(valores, nome):
    """Recusa espaços e controles aqui: o http.client citaria o valor inteiro numa exceção."""
    valor = valores.get(nome, "").strip()
    if not re.fullmatch(r"[!-~]+", valor):
        raise ErroInternetArchive(f"{nome} está vazia ou tem caracteres inválidos")
    return valor


def _caminho(item, nome):
    if not ITEM_VALIDO.fullmatch(item):
        raise ValueError(f"identificador de item inválido: {item!r}")
    if not nome or nome.startswith("/") or ".." in nome.split("/"):
        raise ValueError(f"nome de arquivo inválido: {nome!r}")
    return f"{item}/{urllib.parse.quote(nome)}"


def _valor_de_cabecalho(valor):
    texto = str(valor)
    return texto if TEXTO_DE_CABECALHO.fullmatch(texto) else f"uri({urllib.parse.quote(texto)})"


def _cabecalhos_de_metadados(metadados):
    cabecalhos = {}
    for nome, valor in metadados.items():
        if not METADADO_VALIDO.fullmatch(nome):
            raise ValueError(f"nome de metadado inválido: {nome!r}")
        chave = nome.replace("_", "--")  # o ias3 lê "--" como "_", que o HTTP não aceita
        if isinstance(valor, (list, tuple)):
            for n, parte in enumerate(valor, 1):
                cabecalhos[f"x-archive-meta{n:02d}-{chave}"] = _valor_de_cabecalho(parte)
        else:
            cabecalhos[f"x-archive-meta-{chave}"] = _valor_de_cabecalho(valor)
    return cabecalhos


def _destino_do_redirecionamento(origem, erro):
    """O Location do 307, só se a credencial puder ir junto: https dentro do archive.org."""
    destino = urllib.parse.urljoin(origem, erro.headers.get("Location") or "")
    partes = urllib.parse.urlsplit(destino)
    host = partes.hostname or ""
    if partes.scheme != "https" or not (host == DOMINIO or host.endswith("." + DOMINIO)):
        raise ErroInternetArchive(f"redirecionamento recusado para {partes.scheme}://{host}")
    return destino


def _temporario(status):
    return status == 429 or status >= 500


def _motivo(erro):
    """Status e o <Code> do S3. O resto do corpo fica de fora: pode ecoar os cabeçalhos."""
    try:
        corpo = erro.read(2000) if erro.fp else b""
    except (OSError, http.client.HTTPException):  # o status basta para decidir se repete
        corpo = b""
    codigo = re.search(rb"<Code>(\w+)</Code>", corpo)
    return f"HTTP {erro.code}" + (f" {codigo.group(1).decode()}" if codigo else "")


class InternetArchiveClient:
    def __init__(self, credenciais, abrir=None, dormir=time.sleep):
        self._credenciais = credenciais
        self._abrir = abrir or ritmo.criar_opener().open
        self._dormir = dormir

    def url_publica(self, item, nome):
        return f"{URL_PUBLICA}/{_caminho(item, nome)}"

    def enviar(self, dados, item, nome, metadados=None):
        """Envia os bytes como o arquivo `nome` do item, criando o item se preciso."""
        if not dados:
            raise ValueError("arquivo vazio")
        caminho = _caminho(item, nome)
        cabecalhos = {
            "Authorization": f"LOW {self._credenciais.acesso}:{self._credenciais.segredo}",
            "Content-Type": mimetypes.guess_type(nome)[0] or "application/octet-stream",
            "Content-MD5": hashlib.md5(dados).hexdigest(),
            "x-archive-auto-make-bucket": "1",
            "x-archive-queue-derive": "0",
            "x-archive-keep-old-version": "1",
            **_cabecalhos_de_metadados(metadados or {}),
        }
        self._pedir("PUT", f"{URL_ENVIO}/{caminho}", cabecalhos, dados)
        return Copia(self.url_publica(item, nome), hashlib.sha256(dados).hexdigest(), len(dados))

    def conferir(self, dados, item, nome):
        """True se o item já tem `nome` com o mesmo tamanho e MD5; False se falta ou difere."""
        _caminho(item, nome)
        return (nome, str(len(dados)), hashlib.md5(dados).hexdigest()) in self.listar(item)

    def listar(self, item):
        """{(nome, tamanho, md5)} dos arquivos que o item já tem; vazio se ele não existe."""
        metadados = self._metadados(item)
        try:
            return {(a.get("name"), str(a.get("size")), a.get("md5")) for a in metadados.get("files", [])}
        except (TypeError, AttributeError) as e:
            raise ErroInternetArchive(f"resposta de metadados ilegível para o item {item}") from e

    def dono(self, item):
        """A conta que criou o item (o campo público `uploader`), ou None se ele não diz."""
        try:
            return self._metadados(item).get("metadata", {}).get("uploader")
        except AttributeError as e:
            raise ErroInternetArchive(f"resposta de metadados ilegível para o item {item}") from e

    def conta(self):
        """O usuário das chaves, no mesmo formato do `uploader` dos itens."""
        autorizacao = f"LOW {self._credenciais.acesso}:{self._credenciais.segredo}"
        resposta = self._pedir("GET", f"{URL_ENVIO}/?check_auth=1", {"Authorization": autorizacao})
        usuario = self._objeto(resposta, "da conta").get("username")
        if not usuario:
            raise ErroInternetArchive("o Internet Archive não informou a conta das chaves")
        return usuario

    def _metadados(self, item):
        if not ITEM_VALIDO.fullmatch(item):
            raise ValueError(f"identificador de item inválido: {item!r}")
        return self._objeto(self._pedir("GET", f"{URL_METADADOS}/{item}", {}), f"de metadados do item {item}")

    def _objeto(self, resposta, origem):
        try:
            objeto = json.loads(resposta)
        except ValueError as e:
            raise ErroInternetArchive(f"resposta {origem} ilegível") from e
        if not isinstance(objeto, dict):
            raise ErroInternetArchive(f"resposta {origem} ilegível")
        return objeto

    def _pedir(self, metodo, url, cabecalhos, dados=None):
        """Faz o pedido, repetindo só o que é temporário."""
        for tentativa in range(1, TENTATIVAS + 1):
            try:
                return self._seguir(metodo, url, cabecalhos, dados)
            except urllib.error.HTTPError as e:  # antes de OSError, de quem herda
                motivo = _motivo(e)
                e.close()
                if not _temporario(e.code):
                    break
            except (OSError, http.client.HTTPException) as e:
                motivo = f"falha de rede: {e}"
            if tentativa < TENTATIVAS:
                self._dormir(2 * tentativa ** 2)
        raise ErroInternetArchive(f"{metodo} {url}: {motivo}")

    def _seguir(self, metodo, url, cabecalhos, dados):
        """Um pedido e os 307 dele: o urllib não reenvia o corpo de um PUT sozinho."""
        for _ in range(MAX_REDIRECIONAMENTOS + 1):
            req = urllib.request.Request(url, data=dados, headers=cabecalhos, method=metodo)
            try:
                with self._abrir(req, timeout=TEMPO_LIMITE) as resposta:
                    return resposta.read()
            except urllib.error.HTTPError as e:
                if e.code != 307:
                    raise
                e.close()
                url = _destino_do_redirecionamento(url, e)
        raise ErroInternetArchive(f"{metodo}: redirecionamentos demais, o último para {url}")
