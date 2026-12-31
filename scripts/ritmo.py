"""Ritmo das requisições: cada uma respeita o limites_de_requisicao/intervalos.json.

Importar este módulo basta para valer em `urllib.request.urlopen`. Quem precisa de um opener
próprio usa `criar_opener`, e não `build_opener`. O controle é um handler do urllib, por isso
vale também em redirecionamentos e novas tentativas, e entre os processos deste computador.
"""
import contextlib
import email.utils
import fcntl
import functools
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

ARQUIVO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "limites_de_requisicao", "intervalos.json")
ESTADO = os.path.expanduser("~/.cache/leis-abertas/ritmo.json")
CODIGO_PARADA = 77  # o mesmo que fila.sh trata como "a fonte recusou acesso"
PORTAS_PADRAO = {"http": 80, "https": 443}
STATUS_COM_ESPERA = (429, 503)

_intervalo_minimo = 0.0
_avisos = set()
_falhas = None  # o _falhas.jsonl onde o coletor registra uma parada


class AcessoNaoPermitido(SystemExit):
    """Para o coletor. Herda de SystemExit para o `except Exception` das novas tentativas não engolir."""

    def __init__(self, motivo, url):
        super().__init__(CODIGO_PARADA)
        self.motivo = motivo
        if _avisar(f"[parada] {motivo}"):
            _registrar_parada(motivo, url)

    def __str__(self):
        return self.motivo


def registrar_paradas_em(caminho):
    """Uma parada é algo que não pôde ser obtido: ganha uma linha no _falhas.jsonl, uma por motivo."""
    global _falhas
    _falhas = str(caminho)


def _registrar_parada(motivo, url):
    if _falhas:
        os.makedirs(os.path.dirname(_falhas), exist_ok=True)
        with open(_falhas, "a", encoding="utf-8") as f:
            f.write(json.dumps({"status": "parado", "url": url, "erro": motivo}, ensure_ascii=False) + "\n")


def taxa(texto):
    """`type=` do argparse para --rps."""
    rps = float(texto)
    if not rps > 0:
        raise ValueError("a taxa deve ser maior que zero")
    return rps


def definir_rps(rps):
    """Aplica o --rps a cada site. Só deixa a coleta mais lenta: vale o maior dos dois intervalos."""
    global _intervalo_minimo
    _intervalo_minimo = 1.0 / rps if rps else 0.0


@functools.lru_cache(maxsize=None)
def _carregar():
    with open(ARQUIVO, encoding="utf-8") as f:
        return json.load(f)


def _avisar(mensagem):
    """Mostra a mensagem uma vez só; diz se foi agora."""
    if mensagem in _avisos:
        return False
    _avisos.add(mensagem)
    print(mensagem, file=sys.stderr, flush=True)
    return True


def _endereco(url):
    """A chave do site no JSON: host em minúsculas, com a porta só quando não é a padrão."""
    partes = urllib.parse.urlsplit(url)
    host = (partes.hostname or "").lower()
    if partes.port and partes.port != PORTAS_PADRAO.get(partes.scheme):
        return f"{host}:{partes.port}"
    return host


def _intervalos(host):
    """{chave: intervalo} que uma requisição ao host precisa respeitar."""
    dados = _carregar()
    site = dados["sites"].get(host)
    if site is None:
        _avisar(f"[aviso] {host} não está no intervalos.json; usando o intervalo padrão")
        site = {"intervalo_s": dados["intervalo_padrao_s"]}
        if host.startswith("sapl.") and host.endswith(".leg.br"):  # na dúvida, conta na soma do Interlegis
            site["servidor"] = "interlegis"
    # um site recém-adicionado só tem o intervalo proposto até o coletor de limites rodar
    intervalo = site.get("intervalo_s", site.get("intervalo_proposto_s", dados["intervalo_padrao_s"]))
    intervalos = {host: max(intervalo, _intervalo_minimo)}
    servidor = site.get("servidor")
    if servidor:
        intervalos["servidor:" + servidor] = dados["servidores"][servidor]["intervalo_s"]
    return intervalos


def _casa(regra, caminho):
    """Regra de robots.txt (RFC 9309): `*` vale por qualquer texto e `$` marca o fim."""
    padrao = re.escape(regra.rstrip("$")).replace(r"\*", ".*")
    return re.match(padrao + ("$" if regra.endswith("$") else ""), caminho)


def _proibido(site, caminho):
    """Só para sites que proíbem robôs por inteiro (`/`): vale a regra mais longa; no empate, permitir."""
    proibidas = site.get("pastas_proibidas", [])
    if "/" not in proibidas or site.get("autorizacao"):
        return False

    def maior(regras):
        return max((len(r) for r in regras if _casa(r, caminho)), default=0)

    return maior(proibidas) > maior(site.get("pastas_permitidas", []))


def _fora_do_horario(horario):
    inicio, fim = horario.split("-")
    agora = time.strftime("%H%M", time.gmtime(time.time()))
    if inicio <= fim:
        return not inicio <= agora <= fim
    return fim < agora < inicio  # o horário atravessa a meia-noite


def conferir_permissao(url):
    host = _endereco(url)
    site = _carregar()["sites"].get(host, {})
    partes = urllib.parse.urlsplit(url)
    caminho = (partes.path or "/") + (f"?{partes.query}" if partes.query else "")
    if _proibido(site, caminho):
        raise AcessoNaoPermitido(f"{host} proíbe robôs em {partes.path or '/'}. Com autorização do órgão, "
                                 "preencha o campo `autorizacao` do site no intervalos.json.", url)
    horario = site.get("horario_utc")
    if horario and _fora_do_horario(horario):
        raise AcessoNaoPermitido(f"{host} só aceita robôs entre {horario} (UTC)", url)


@contextlib.contextmanager
def _proximos():
    """{chave: quando a próxima requisição pode sair}, com trava entre threads e processos."""
    os.makedirs(os.path.dirname(ESTADO), exist_ok=True)
    with open(ESTADO + ".lock", "a") as trava:  # um open por vez: o flock separa também as threads
        fcntl.flock(trava, fcntl.LOCK_EX)
        try:
            with open(ESTADO, encoding="utf-8") as f:
                proximos = json.load(f)
        except (FileNotFoundError, ValueError):
            proximos = {}
        yield proximos
        agora = time.time()
        with open(ESTADO + ".tmp", "w", encoding="utf-8") as f:
            json.dump({chave: quando for chave, quando in proximos.items() if quando > agora}, f)
        os.replace(ESTADO + ".tmp", ESTADO)


def esperar(url):
    """Bloqueia até a requisição poder sair e reserva a vez dela."""
    conferir_permissao(url)
    intervalos = _intervalos(_endereco(url))
    while True:
        with _proximos() as proximos:
            agora = time.time()
            espera = max(proximos.get(chave, 0) for chave in intervalos) - agora
            if espera <= 0:
                proximos.update({chave: agora + intervalo for chave, intervalo in intervalos.items()})
                return
        time.sleep(espera)
        conferir_permissao(url)  # o horário permitido pode ter acabado durante a espera


def _segundos_de_retry_after(valor):
    """Retry-After vem em segundos ou como data HTTP; None se não der para ler."""
    if not valor:
        return None
    if valor.strip().isdigit():
        return int(valor)
    try:
        return email.utils.parsedate_to_datetime(valor).timestamp() - time.time()
    except (TypeError, ValueError):
        return None


def adiar(url, segundos):
    """Empurra a próxima requisição ao site, sem nunca encurtar uma espera já marcada."""
    host = _endereco(url)
    _avisar(f"[aviso] {host} pediu para esperar {segundos:.0f} s (Retry-After)")
    with _proximos() as proximos:
        proximos[host] = max(proximos.get(host, 0), time.time() + segundos)


class Ritmo(urllib.request.BaseHandler):
    handler_order = 900  # antes do HTTPErrorProcessor (1000), para ver o 429 e o 503

    def http_request(self, req):
        esperar(req.full_url)
        return req

    def http_response(self, req, resposta):
        if resposta.code in STATUS_COM_ESPERA:
            segundos = _segundos_de_retry_after(resposta.headers.get("Retry-After"))
            if segundos and segundos > 0:  # uma data já passada não pede espera
                adiar(req.full_url, segundos)
        return resposta

    https_request = http_request
    https_response = http_response


def criar_opener(*handlers):
    return urllib.request.build_opener(Ritmo(), *handlers)


urllib.request.install_opener(criar_opener())
