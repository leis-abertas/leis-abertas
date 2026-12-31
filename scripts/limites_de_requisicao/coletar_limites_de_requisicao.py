"""Lê o robots.txt de cada site de scripts/limites_de_requisicao/intervalos.json e atualiza o intervalo entre requisições.

Guarda também os cabeçalhos de limite da resposta (Retry-After, RateLimit-* e X-RateLimit-*). Eles não mudam
intervalo_s: o Retry-After, por exemplo, diz quanto esperar depois de uma recusa, e não entre requisições.

Uso:
  python3 -I scripts/limites_de_requisicao/coletar_limites_de_requisicao.py              # confere todos os sites do JSON
  python3 -I scripts/limites_de_requisicao/coletar_limites_de_requisicao.py --pendentes  # só os que ainda não foram lidos

Faz uma requisição por site e, no total, no máximo uma por segundo: as câmaras dividem um servidor.
"""
import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from comum import UA, Limitador  # noqa: E402

ARQUIVO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "intervalos.json")
ROBO = "constituicao-md"
REQUISICOES_POR_SEGUNDO = 1
TRABALHADORES = 8
TEMPO_LIMITE_S = 25
SEPARADOR = "\n@@http="
LEITURAS_CONCLUIDAS = ("lido", "sem robots.txt")
CABECALHO_DE_LIMITE = re.compile(r"retry-after|(x-)?rate-?limit.*", re.I)


def grupo_vazio():
    return {"intervalo": None, "proibidas": [], "permitidas": [], "horario": None}


def intervalo_de(campo, valor):
    """Segundos entre requisições em 'Crawl-delay: 60' ou 'Request-rate: 1/5' (1 página a cada 5 s)."""
    if campo == "crawl-delay" and re.fullmatch(r"\d+(\.\d+)?", valor):
        return float(valor) or None  # zero não é um intervalo
    taxa = re.fullmatch(r"(\d+)/(\d+)([smh]?)(\s+\d{4}-\d{4})?", valor) if campo == "request-rate" else None
    if taxa and int(taxa[1]):
        return int(taxa[2]) * {"": 1, "s": 1, "m": 60, "h": 3600}[taxa[3]] / int(taxa[1])
    return None


def aplicar(grupo, campo, valor):
    if campo == "disallow" and valor:
        grupo["proibidas"].append(valor)
    elif campo == "allow" and valor:
        grupo["permitidas"].append(valor)
    elif campo == "visit-time":
        grupo["horario"] = valor
    elif intervalo_de(campo, valor) is not None:
        grupo["intervalo"] = max(grupo["intervalo"] or 0, intervalo_de(campo, valor))


def regras_para(texto, robo=ROBO):
    """Regras do grupo do robô ou, na falta dele, do grupo '*'."""
    grupos, agentes, em_regras = {}, [], False
    for linha in texto.splitlines():
        campo, dois_pontos, valor = linha.split("#", 1)[0].partition(":")
        campo, valor = campo.strip().lower(), valor.strip()
        if not dois_pontos:
            continue
        if campo == "user-agent":
            if em_regras:
                agentes, em_regras = [], False
            agentes.append(valor.lower())
            grupos.setdefault(valor.lower(), grupo_vazio())
        elif campo in ("allow", "disallow", "crawl-delay", "request-rate", "visit-time"):
            em_regras = True
            for agente in agentes:
                aplicar(grupos[agente], campo, valor)
    return grupos.get(robo) or grupos.get("*") or grupo_vazio()


def separar_resposta(bruto):
    """(cabeçalhos da última resposta, corpo) da saída do curl, que repete os cabeçalhos a cada redirecionamento."""
    cabecalhos = {}
    while bruto.startswith("HTTP/"):
        bloco, *resto = re.split(r"\r?\n\r?\n", bruto, maxsplit=1)
        bruto = resto[0] if resto else ""
        pares = (linha.partition(":") for linha in bloco.splitlines()[1:])
        cabecalhos = {nome.strip().lower(): valor.strip() for nome, _, valor in pares}
    return cabecalhos, bruto.removeprefix("\ufeff")


def cabecalhos_de_limite(cabecalhos):
    return {n: v for n, v in cabecalhos.items() if CABECALHO_DE_LIMITE.fullmatch(n)}


def baixar_robots(host):
    """(código HTTP, texto, cabeçalhos de limite). Código 0 é falha de rede.

    Usa o curl porque o TLS do Python falha em alguns sites.
    """
    r = subprocess.run(["curl", "-sL", "--compressed", "-m", str(TEMPO_LIMITE_S), "-A", UA, "-D", "-",
                        "-w", SEPARADOR + "%{http_code}", f"https://{host}/robots.txt"],
                       capture_output=True)
    bruto, _, codigo = r.stdout.decode("utf-8", "replace").rpartition(SEPARADOR)
    cabecalhos, texto = separar_resposta(bruto)
    return (int(codigo or 0) if r.returncode == 0 else 0), texto, cabecalhos_de_limite(cabecalhos)


def situacao(codigo, texto):
    if codigo == 200:
        return "lido" if re.search(r"(?im)^\s*user-agent\s*:", texto) else "sem robots.txt"
    if codigo in (404, 410):
        return "sem robots.txt"
    return f"HTTP {codigo}" if codigo else "sem resposta"


def atualizar(site, codigo, texto, limites, hoje):
    """Site com o resultado. Falha não apaga o que uma leitura anterior já tinha encontrado."""
    estado = situacao(codigo, texto)
    novo = {**site, "robots": estado, "conferido_em": hoje}
    if estado in LEITURAS_CONCLUIDAS:
        regras = regras_para(texto if estado == "lido" else "")
        novo["intervalo_publicado_s"] = regras["intervalo"]
        novo["pastas_proibidas"] = regras["proibidas"]
        for chave, valor in (("pastas_permitidas", regras["permitidas"]), ("horario_utc", regras["horario"])):
            novo.pop(chave, None)
            if valor:
                novo[chave] = valor
    anteriores = {} if estado in LEITURAS_CONCLUIDAS else novo.get("cabecalhos_de_limite", {})
    novo.pop("cabecalhos_de_limite", None)
    if anteriores or limites:
        novo["cabecalhos_de_limite"] = {**anteriores, **limites}
    publicado = novo.get("intervalo_publicado_s")
    novo["intervalo_s"] = novo["intervalo_proposto_s"] if publicado is None else publicado
    novo["origem"] = "proposto" if publicado is None else "robots.txt"
    return novo


def pendentes(sites):
    return [host for host, site in sites.items() if site.get("robots") not in LEITURAS_CONCLUIDAS]


def gravar_json(dados):
    temporario = ARQUIVO + ".tmp"
    with open(temporario, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(temporario, ARQUIVO)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--pendentes", action="store_true", help="só sites sem leitura ou com falha")
    a = p.parse_args()
    with open(ARQUIVO, encoding="utf-8") as f:
        dados = json.load(f)
    sites, hoje = dados["sites"], dt.date.today().isoformat()
    hosts = pendentes(sites) if a.pendentes else list(sites)
    limite = Limitador(REQUISICOES_POR_SEGUNDO)

    def conferir(host):
        limite.esperar()
        return host, atualizar(sites[host], *baixar_robots(host), hoje)

    with ThreadPoolExecutor(TRABALHADORES) as pool:
        for n, (host, site) in enumerate(pool.map(conferir, hosts), 1):
            sites[host] = site
            if n % 50 == 0 or n == len(hosts):
                gravar_json(dados)
                print(f"{n}/{len(hosts)}", flush=True)


if __name__ == "__main__":
    main()
