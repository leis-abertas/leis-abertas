"""Baixa legislação municipal dos diários oficiais das associações estaduais de municípios.

O direito municipal é a maior lacuna do acervo — 5.570 municípios, nenhum índice nacional. Mas ele
não está espalhado em 5.570 portais: a maioria dos municípios publica no **diário oficial da
associação estadual** a que pertence, e todas essas associações usam a mesma plataforma, reunida
em `diariomunicipal.com.br`. São ~24 diários que, somados, cobrem milhares de municípios — o
equivalente municipal do que o DOU é para a União.

Cada edição é um PDF único com todos os atos do dia, de todos os municípios daquela associação,
na forma:

    ESTADO DO RIO GRANDE DO SUL
    PREFEITURA MUNICIPAL DE SANTA CRUZ DO SUL
    ...
    PROCURADORIA GERAL DO MUNICÍPIO
    LEI Nº 10.574, DE 14 DE OUTUBRO DE 2026.
    <ementa e texto>
    Publicado por:
    <nome>
    Código Identificador:481AA0F1

O `Código Identificador` fecha cada ato e divide a edição; a identidade inclui também a fonte/edição, pois códigos podem reaparecer em dias diferentes. O município
vem do cabeçalho de seção mais recente.

O PDF é reconstruído por coordenadas de palavras e diagramação vetorial: colunas são
lidas da esquerda para a direita, com tabelas e faixas em largura total preservadas.
Layouts ambíguos falham explicitamente. O cache textual é versionado e os documentos
anteriores exigem reconciliação por edição/código, em vez de serem pulados por caminho.

O calendário público permite consultar edições históricas por data. `--de` e `--ate`
consultam esse formulário, preservando cookie e token CSRF, e guardam os resultados para retomar
sem repetir consultas. Também são incluídas as edições extraordinárias do dia.

    python3 -I scripts/baixar_municipal.py              # a edição de hoje de todas as associações
    python3 -I scripts/baixar_municipal.py --listar     # só mostra as associações e o que acharia
    python3 -I scripts/baixar_municipal.py --assoc famurs,amm-mg
"""
import argparse
import datetime as dt
import html
import gzip
import hashlib
from http.cookiejar import CookieJar
import json
from pathlib import Path
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from repositorios import LIGACOES, exigir_links  # noqa: E402
from coletor import Coletor  # noqa: E402
import copia_original  # noqa: E402
from comum import Limitador, slugify, yaml_str  # noqa: E402
from classificador_municipal import (CLASSIFICADOR_SHA, PENDENTE, SEM_MUNICIPIO, cadastro_por_uf,  # noqa: E402
                                     classificar)
from vocabulario import normalizar_chave  # noqa: E402
import ritmo
import registro_edicoes
from extrair_diario_municipal import VERSAO, caminhos_cache, texto_colunas_cache

EXTRACAO_ATUAL = {}

RAIZ = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "municipais"))
PORTAL = "https://www.diariomunicipal.com.br/"
UA = "Mozilla/5.0 (compatible; constituicao-md/1.0)"

def http(url, limite, tentativas=3, timeout=300):
    import time
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*",
                                               "Accept-Encoding": "identity"})
    ultimo = None
    for n in range(tentativas):
        limite.esperar()
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read()
        except Exception as e:
            ultimo = e
            time.sleep(3 * (n + 1) ** 2)
    raise RuntimeError(f"falhou após {tentativas} tentativas: {url}: {ultimo}")


def associacoes(limite):
    """Os diários listados no portal: ('famurs', 'https://…/famurs/')."""
    st, bruto = http(PORTAL, limite, timeout=90)
    pagina = bruto.decode("utf-8", errors="replace")
    vistos, saida = set(), []
    for href in re.findall(r'href="(https://www\.diariomunicipal\.com\.br/([a-z0-9-]+)/)"', pagina):
        url, slug = href
        if slug not in vistos:
            vistos.add(slug)
            saida.append((slug, url))
    return saida


def link_da_edicao(url_assoc, limite):
    """A URL do PDF da edição corrente, que a página da associação expõe."""
    st, bruto = http(url_assoc, limite, timeout=90)
    pagina = bruto.decode("utf-8", errors="replace")
    for href in re.findall(r'href="([^"]*voxtecnologia[^"]*\.pdf[^"]*)"', pagina):
        return html.unescape(href)
    return None


def limites_da_pagina(slug, url, pagina):
    """Só o calendário e o card explicitamente chamado 'ultima-edicao' definem limites."""
    anos = re.search(r'<select[^>]*name="calendar\[year\]"[^>]*>(.*?)</select>', pagina, re.S)
    valores = [int(a) for a in re.findall(r'<option value="(\d{4})"', anos.group(1))] if anos else []
    card = re.search(r'<figure[^>]*id="ultima-edicao"[^>]*>(.*?)</figure>', pagina, re.S)
    ultima = fonte = None
    if card:
        data = re.search(r'<span[^>]*>\s*(\d{2})/(\d{2})/(\d{4})\s*</span>', card.group(1))
        link = re.search(r'<a[^>]*href="([^"]+)"', card.group(1))
        if data:
            try:
                ultima = dt.date(int(data.group(3)), int(data.group(2)), int(data.group(1))).isoformat()
            except ValueError:
                pass
        if link:
            fonte = html.unescape(link.group(1))
    return {"assoc": slug, "fonte": url, "primeiro_ano_calendario": min(valores) if valores else None,
            "ultima_circulacao": ultima, "pdf_ultima_edicao": fonte,
            "evidencia": 'select calendar[year] e figure id="ultima-edicao"',
            "pagina_sha256": hashlib.sha256(pagina.encode()).hexdigest(),
            "consultado_em": dt.date.today().isoformat()}


def guardar_limites(slug, limites):
    destino = os.path.join(RAIZ, "_indice", "_limites", slug + ".json")
    os.makedirs(os.path.dirname(destino), exist_ok=True)
    with open(destino + ".tmp", "w", encoding="utf-8") as f:
        json.dump(limites, f, ensure_ascii=False, indent=2)
    os.replace(destino + ".tmp", destino)


# O calendário responde com este "erro", em JSON e HTTP 200, a todo dia sem edição: fins de
# semana, feriados e os anos antes de a associação começar a publicar. Das 2.505 linhas de
# municipais/_calendario_falhas.jsonl (11/12/2026), 2.504 eram esta resposta, 1.197 delas em fim
# de semana; a outra era um timeout. Falha de rede ou HTTP 5xx chega com outro texto.
CALENDARIO_SEM_EDICAO = "Ocorreu um erro inesperado!"


def sem_edicao(resultado):
    """Se a resposta do calendário quer dizer "não houve edição neste dia", e não uma falha."""
    return resultado.get("error") == CALENDARIO_SEM_EDICAO


def dia_de_sondagem(ano, mes):
    """O primeiro dia útil a partir do dia 15: fim de semana nunca tem edição e daria falso vazio."""
    dia = dt.date(ano, mes, 15)
    while dia.weekday() >= 5:
        dia += dt.timedelta(days=1)
    return dia


def inicio_sondado(primeiro_ano, consultar, hoje, folga_meses=2):
    """Acha o mês da primeira edição consultando um dia por mês, em vez de todos os dias.

    O `select` do calendário lista anos desde 2009 para todas as associações, mesmo as que só
    começaram a publicar em 2011 ou 2012. Sem esta sondagem, o histórico consulta dia a dia
    anos inteiros sem edição. `consultar(dia)` devolve a resposta do calendário. Uma resposta
    com erro torna a sondagem inconclusiva (None), e o chamador volta ao limite do `select`.
    A folga de meses cobre um dia de sondagem que caia num feriado.
    """
    for ano in range(primeiro_ano, hoje.year + 1):
        for mes in range(1, 13):
            dia = dia_de_sondagem(ano, mes)
            if dia > hoje:
                return None
            resultado = consultar(dia)
            if sem_edicao(resultado):
                continue
            if resultado.get("error") or "edicao" not in resultado:
                return None
            if resultado["edicao"]:
                indice = max(ano * 12 + mes - 1 - folga_meses, primeiro_ano * 12)
                return dt.date(indice // 12, indice % 12 + 1, 1)
    return None


def intervalo_disponivel(slug, inicio, fim, limites):
    """O índice local confirmado nunca é invalidado por um card mais antigo do portal."""
    ano = limites.get("primeiro_ano_calendario")
    ultima = limites.get("ultima_circulacao")
    inicio_disponivel = dt.date(ano, 1, 1) if ano else inicio
    if limites.get("inicio_sondado"):
        inicio_disponivel = dt.date.fromisoformat(limites["inicio_sondado"])
    fim_disponivel = dt.date.fromisoformat(ultima) if ultima else fim
    conhecidos = []
    pasta = os.path.join(RAIZ, "_indice", slug)
    if os.path.isdir(pasta):
        for arquivo in os.listdir(pasta):
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", arquivo):
                continue
            with open(os.path.join(pasta, arquivo), encoding="utf-8") as f:
                edicoes = json.load(f)
            conhecidos.extend(dt.date.fromisoformat(e["data"]) for e in edicoes)
    if conhecidos:
        inicio_disponivel = min(inicio_disponivel, min(conhecidos))
        if max(conhecidos) > fim_disponivel:
            # O card contradiz uma edição efetivamente localizada: o limite superior é incerto.
            fim_disponivel = fim
    return max(inicio, inicio_disponivel), min(fim, fim_disponivel)


def consultar_calendario(opener, url, token, dia, sufixo, limite):
    """Uma consulta ao calendário público: a edição normal (sufixo "") ou a extra ("/extra")."""
    dados = urllib.parse.urlencode({"calendar[day]": dia.day, "calendar[month]": dia.month,
            "calendar[year]": dia.year, "calendar[_token]": token}).encode()
    limite.esperar()
    req = urllib.request.Request(url.rstrip("/") + "/materia/calendario" + sufixo,
                                 data=dados, headers={"User-Agent": UA})
    try:
        with opener.open(req, timeout=90) as r:
            return json.load(r)
    except Exception as e:
        return {"error": str(e)}


def edicoes_historicas(slug, url, inicio, fim, limite, total=None):
    """Consulta o mesmo formulário e os mesmos endpoints usados pelo calendário público."""
    limites_cache = os.path.join(RAIZ, "_indice", "_limites", slug + ".json")
    limites_anteriores = {}
    if os.path.exists(limites_cache):
        with open(limites_cache, encoding="utf-8") as f:
            limites_anteriores = json.load(f)
        if limites_anteriores.get("consultado_em") == dt.date.today().isoformat():
            de, ate = intervalo_disponivel(slug, inicio, fim, limites_anteriores)
            if de > ate:
                print(f"{slug}: intervalo fora dos limites oficiais conhecidos; sem consultas diárias", flush=True)
                return
    opener = ritmo.criar_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
    limite.esperar()
    with opener.open(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=90) as r:
        pagina = r.read().decode("utf-8", errors="replace")
    token = re.search(r'name="calendar\[_token\]"[^>]*value="([^"]+)"', pagina)
    if not token:
        raise RuntimeError("formulário do calendário sem token CSRF")
    limites = limites_da_pagina(slug, url, pagina)
    # A primeira edição não muda: sonda uma vez e reaproveita nas execuções seguintes.
    sondado = limites_anteriores.get("inicio_sondado")
    if not sondado and limites.get("primeiro_ano_calendario") and inicio < dt.date.today():
        def consultar(dia):
            return consultar_calendario(opener, url, html.unescape(token.group(1)), dia, "", limite)
        achado = inicio_sondado(limites["primeiro_ano_calendario"], consultar, dt.date.today())
        sondado = achado.isoformat() if achado else None
    if sondado:
        limites["inicio_sondado"] = sondado
    guardar_limites(slug, limites)
    inicio, fim = intervalo_disponivel(slug, inicio, fim, limites)
    if inicio > fim:
        print(f"{slug}: intervalo fora dos limites oficiais conhecidos; sem consultas diárias", flush=True)
        return
    n_falhas = 0
    dia = inicio
    while dia <= fim:
        cache = os.path.join(RAIZ, "_indice", slug, dia.isoformat() + ".json")
        if os.path.exists(cache):
            with open(cache, encoding="utf-8") as f:
                edicoes = json.load(f)
        else:
            edicoes = []
            consulta_completa = True
            for sufixo in ("", "/extra"):
                resultado = consultar_calendario(opener, url, html.unescape(token.group(1)), dia, sufixo, limite)
                if sem_edicao(resultado):
                    continue  # dia sem edição: entra no cache como lista vazia e não é consultado de novo
                if resultado.get("error") or "edicao" not in resultado:
                    consulta_completa = False
                    n_falhas += 1
                    if total is not None:
                        total["erro"] += 1
                    os.makedirs(RAIZ, exist_ok=True)
                    with open(os.path.join(RAIZ, "_calendario_falhas.jsonl"), "a", encoding="utf-8") as f:
                        f.write(json.dumps({"assoc": slug, "data": dia.isoformat(), "endpoint": sufixo,
                                            "resposta": resultado}, ensure_ascii=False) + "\n")
                    continue
                for edicao in resultado["edicao"]:
                    link = resultado["url_arquivos"] + edicao["link_diario"] + ".pdf"
                    edicoes.append({"fonte": link, "data": edicao.get("data_circulacao", dia.isoformat()),
                                    "numero": edicao["numero_edicao"]})
            if consulta_completa:
                os.makedirs(os.path.dirname(cache), exist_ok=True)
                with open(cache + ".tmp", "w", encoding="utf-8") as f:
                    json.dump(edicoes, f, ensure_ascii=False)
                os.replace(cache + ".tmp", cache)
        for edicao in edicoes:
            yield edicao["fonte"], dt.date.fromisoformat(edicao["data"]), edicao["numero"]
        dia += dt.timedelta(days=1)
    if n_falhas:
        print(f"{slug}: {n_falhas} consultas de calendário inconclusivas; ver _calendario_falhas.jsonl", flush=True)


def data_do_link(link):
    m = re.search(r"_(\d{4}-\d{2}-\d{2})_", link)
    return dt.date.fromisoformat(m.group(1)) if m else dt.date.today()


def texto_do_pdf(caminho):
    """Geometria por página, com cache versionado e prova do PDF/texto."""
    global EXTRACAO_ATUAL
    texto = texto_colunas_cache(caminho)
    _, meta = caminhos_cache(caminho)
    EXTRACAO_ATUAL = {**json.loads(meta.read_text()), "pdf": str(caminho)}
    return texto


MUNICIPIOS = {}
IBGE_URL = "https://servicodados.ibge.gov.br/api/v1/localidades/municipios?orderBy=nome"


def municipios_ibge():
    """Vocabulário oficial por UF, baixado uma vez e reutilizado nas retomadas."""
    if MUNICIPIOS:
        return MUNICIPIOS
    cache = os.path.join(RAIZ, "_indice", "ibge-municipios.json")
    if os.path.exists(cache):
        with open(cache, encoding="utf-8") as f:
            dados = json.load(f)
    else:
        with urllib.request.urlopen(IBGE_URL, timeout=90) as r:
            bruto = r.read()
        if bruto.startswith(b"\x1f\x8b"):
            bruto = gzip.decompress(bruto)
        dados = json.loads(bruto)
        if not isinstance(dados, list) or len(dados) < 5000:
            raise RuntimeError("IBGE não devolveu o cadastro esperado de municípios")
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        with open(cache + ".tmp", "w", encoding="utf-8") as f:
            json.dump(dados, f, ensure_ascii=False)
        os.replace(cache + ".tmp", cache)
    MUNICIPIOS.update(cadastro_por_uf(dados))
    return MUNICIPIOS


def gravar_referencia(ato, data, fonte):
    dados = {"uf":ato.uf,"municipio":ato.municipio,"codigo_identificador":ato.codigo,
             "titulo":ato.titulo,"tipo":ato.tipo,"numero":ato.numero,
             "data_publicacao":str(data),"fonte":fonte,"cobertura":ato.cobertura,
             "extrator":VERSAO,"sha256_classificador":CLASSIFICADOR_SHA,"sha256_extrator":EXTRACAO_ATUAL["sha256_extrator"],"sha256_pdf":EXTRACAO_ATUAL["sha256_pdf"],
             "sha256_bloco":hashlib.sha256(ato.bloco.encode()).hexdigest(),"texto":ato.bloco}
    caminho = Path(RAIZ)/"_referencias/diarios"/VERSAO/EXTRACAO_ATUAL["sha256_pdf"]/(ato.codigo+".json")
    caminho.parent.mkdir(parents=True,exist_ok=True)
    temporario=caminho.with_suffix(".json.tmp")
    temporario.write_text(json.dumps(dados,ensure_ascii=False,indent=2))
    temporario.replace(caminho)
    return caminho


def campos_da_edicao(uf, data_edicao):
    """O PDF é enviado uma vez por edição: todas as normas recebem os mesmos campos."""
    pdf = EXTRACAO_ATUAL.get("pdf")
    if pdf and "copia" not in EXTRACAO_ATUAL:
        EXTRACAO_ATUAL["copia"] = copia_original.campos(Path(pdf).read_bytes(), uf, "diarios", data_edicao.year,
                                                        os.path.basename(pdf))
    return EXTRACAO_ATUAL.get("copia", [])


def gravar(ato, data_edicao, link):
    norma, uf, titulo, codigo = ato.norma, ato.uf, ato.titulo, ato.codigo
    municipio, numero, data, ano, corpo = norma.municipio, norma.numero, norma.data, norma.ano, norma.corpo
    # o nome do arquivo sai da chave canônica ("lei ordinaria"), não da pasta no plural; e o
    # nome do município perde o acento, para que o caminho seja o mesmo em qualquer sistema
    slug = slugify(f"{slugify(ato.tipo)}-{numero or codigo}-{ano}-{codigo}")[:110]
    md = os.path.join(RAIZ, uf, slugify(normalizar_chave(municipio))[:60], norma.pasta, ano, slug + ".md")
    if os.path.exists(md):
        anterior = Path(md).read_text()
        if (f'extrator: "{VERSAO}"' in anterior
                and f'sha256_classificador: {yaml_str(CLASSIFICADOR_SHA)}' in anterior
                and f'sha256_extrator: {yaml_str(EXTRACAO_ATUAL.get("sha256_extrator", ""))}' in anterior
                and f'fonte: {yaml_str(link)}' in anterior
                and f'sha256_pdf: {yaml_str(EXTRACAO_ATUAL.get("sha256_pdf", ""))}' in anterior
                and anterior.split("\n# ",1)[-1].split("\n\n",1)[-1].strip()==corpo.strip()):
            return False
        raise RuntimeError("documento existente exige reconciliação por fonte/edição+código: " + md)
    if not EXTRACAO_ATUAL.get("sha256_pdf"):
        raise RuntimeError("extração sem proveniência verificável do PDF")
    copia = [f"{k}: {yaml_str(v)}" for k, v in campos_da_edicao(uf, data_edicao)]
    cab = ["---", f"titulo: {yaml_str(titulo)}", f"uf: {yaml_str(uf)}",
           f"municipio: {yaml_str(municipio)}", f"tipo: {yaml_str(norma.tipo_nome)}",
           f"numero: {yaml_str(numero)}", f"data: {data if data else yaml_str('')}", f"ano: {yaml_str(ano)}",
           "revogada: null", 'versao_texto: "publicação original"',
           f"extrator: {yaml_str(VERSAO)}", f"sha256_classificador: {yaml_str(CLASSIFICADOR_SHA)}", f"sha256_extrator: {yaml_str(EXTRACAO_ATUAL['sha256_extrator'])}", f"sha256_pdf: {yaml_str(EXTRACAO_ATUAL['sha256_pdf'])}",
           f"sha256_texto_pdf: {yaml_str(EXTRACAO_ATUAL['sha256_texto'])}",
           f"publicacao: {yaml_str('Diário Oficial de ' + data_edicao.strftime('%d/%m/%Y'))}",
           f"data_publicacao: {data_edicao.isoformat()}",
           f"codigo_identificador: {yaml_str(codigo)}", f"fonte: {yaml_str(link)}",
           *copia, f"baixado_em: {dt.date.today().isoformat()}", "---", ""]
    if norma.data_na_fonte:
        cab[-2:-2] = [f"data_na_epigrafe: {yaml_str(norma.data_na_fonte)}",
                      f"observacao_data: {yaml_str(norma.observacao_data)}"]
    os.makedirs(os.path.dirname(md), exist_ok=True)
    tmp = md + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("\n".join(cab) + f"# {titulo}\n\n" + corpo + "\n")
    os.replace(tmp, md)
    return True


def verificar_edicao_reconciliada(link):
    resultado = subprocess.run(
        ["rg", "-l", "-F", "--follow", "--no-ignore",
         "--glob", "*.md", "--glob", "!_*",
         "fonte: " + yaml_str(link), RAIZ], capture_output=True, text=True)
    if resultado.returncode not in (0, 1):
        raise RuntimeError("não foi possível verificar documentos anteriores da edição")
    for caminho in resultado.stdout.splitlines():
        anterior = Path(caminho).read_text()
        if (f'extrator: "{VERSAO}"' not in anterior
                or f'sha256_classificador: {yaml_str(CLASSIFICADOR_SHA)}' not in anterior
                or f'sha256_extrator: {yaml_str(EXTRACAO_ATUAL.get("sha256_extrator", ""))}' not in anterior
                or f'sha256_pdf: {yaml_str(EXTRACAO_ATUAL["sha256_pdf"])}' not in anterior):
            raise RuntimeError("edição possui versão anterior não reconciliada: " + caminho)


def motivo_da_falha(ato):
    """"" quando o ato pode ser gravado. O link da UF é exigido antes dos erros que dependem dela."""
    if ato.erro not in (PENDENTE, SEM_MUNICIPIO):
        exigir_link_municipal(ato.uf)
    return registro_edicoes.mensagem_da_falha(ato)


def chave_da_falha(registro):
    return registro.get("fonte"), registro.get("codigo"), registro.get("erro")


def falhas_de_atos_registradas(caminho):
    """As chaves das falhas de atos já no _falhas.jsonl, para uma nova execução não as repetir."""
    if not os.path.exists(caminho):
        return set()
    with open(caminho, encoding="utf-8") as f:
        return {chave_da_falha(json.loads(linha)) for linha in f if '"codigo"' in linha}


def registrar_falha_do_ato(falhas, registradas, registro):
    if chave_da_falha(registro) in registradas:
        return
    registradas.add(chave_da_falha(registro))
    falhas.write(json.dumps(registro, ensure_ascii=False) + "\n")
    falhas.flush()


def exigir_link_municipal(uf):
    """O DF não tem municípios, nem link."""
    if f"municipais/{uf}" in LIGACOES:
        exigir_links(f"municipais/{uf}")


class ColetorMunicipal(Coletor):
    def ler_argumentos(self):
        ap = argparse.ArgumentParser(description=__doc__)
        ap.add_argument("--assoc", default="", help="só estas associações (ex.: famurs,amm-mg)")
        ap.add_argument("--listar", action="store_true")
        ap.add_argument("--rps", type=ritmo.taxa, help="só deixa a coleta mais lenta que o intervalos.json")
        ap.add_argument("--de", type=dt.date.fromisoformat, help="início do calendário histórico (AAAA-MM-DD)")
        ap.add_argument("--ate", type=dt.date.fromisoformat, help="fim do calendário histórico (AAAA-MM-DD)")
        self.ap = ap
        return ap.parse_args()

    def destinos(self, a):
        return []  # a UF só aparece no diário: coletar() confere antes de gravar cada ato

    def coletar(self, a):
        ap = self.ap
        ritmo.definir_rps(a.rps)
        ritmo.registrar_paradas_em(os.path.join(RAIZ, "_falhas.jsonl"))
        if a.ate and not a.de:
            ap.error("--ate exige --de")
        if a.de and (a.ate or dt.date.today()) < a.de:
            ap.error("--ate deve ser igual ou posterior a --de")

        municipios_ibge()
        limite = Limitador()
        alvo = {s.strip() for s in a.assoc.split(",") if s.strip()}
        lista = [(s, u) for s, u in associacoes(limite) if not alvo or s in alvo]
        print(f"{len(lista)} diários: {', '.join(s for s, _ in lista)}", flush=True)
        if a.listar:
            return

        os.makedirs(RAIZ, exist_ok=True)
        falhas_path = os.path.join(RAIZ, "_falhas.jsonl")
        copia_original.registrar_falhas_em(falhas_path)
        total = {"ok": 0, "pulado": 0, "sem_norma": 0, "referencias_parciais": 0, "sem_edicao": 0, "erro": 0}
        registradas = falhas_de_atos_registradas(falhas_path)
        with open(falhas_path, "a", encoding="utf-8") as falhas:
            for slug, url in lista:
                try:
                    edicoes = edicoes_historicas(slug, url, a.de or dt.date.today(), a.ate or dt.date.today(), limite, total)
                    for link, data_circulacao, numero_edicao in edicoes:
                        try:
                            if not link:
                                total["sem_edicao"] += 1
                                falhas.write(json.dumps({"assoc": slug, "status": "sem_edicao",
                                                         "data": dt.date.today().isoformat()}, ensure_ascii=False) + "\n")
                                print(f"{slug}: sem edição publicada hoje", flush=True)
                                continue
                            data_edicao = data_circulacao or data_do_link(link)
                            pdf = os.path.join(RAIZ, "_fonte", slug, f"{data_edicao.isoformat()}{'-' + slugify(numero_edicao) if numero_edicao else ''}.pdf")
                            if not os.path.exists(pdf):
                                st, dados = http(link, limite)
                                if not dados.startswith(b"%PDF"):
                                    raise RuntimeError("a edição não veio como PDF")
                                os.makedirs(os.path.dirname(pdf), exist_ok=True)
                                with open(pdf + ".tmp", "wb") as f:
                                    f.write(dados)
                                os.replace(pdf + ".tmp", pdf)

                            n_ok = n_pulado = n_sem = n_ref = n_falha = 0
                            texto = texto_do_pdf(pdf)
                            verificar_edicao_reconciliada(link)
                            atos = list(classificar(texto, municipios_ibge(), data_edicao))
                            for ato in atos:
                                if ato.cobertura:
                                    gravar_referencia(ato, data_edicao, link)
                                    n_ref += 1
                                    continue
                                if not ato.norma and not ato.erro:
                                    n_sem += 1
                                    continue
                                motivo = motivo_da_falha(ato)
                                if motivo:
                                    registrar_falha_do_ato(falhas, registradas, {
                                        "assoc": slug, "fonte": link, "codigo": ato.codigo, "erro": motivo})
                                    n_falha += 1
                                    continue
                                if gravar(ato, data_edicao, link):
                                    n_ok += 1
                                else:
                                    n_pulado += 1
                            registro_edicoes.registrar(RAIZ, registro_edicoes.linha_da_edicao(
                                link, data_edicao, registro_edicoes.JA_ATUAL, atos))
                            total["ok"] += n_ok
                            total["pulado"] += n_pulado
                            total["sem_norma"] += n_sem
                            total["referencias_parciais"] += n_ref
                            total["erro"] += bool(n_falha)  # edição com ato em falha é parcial
                            print(f"{slug} {data_edicao}: {n_ok} normas novas, {n_pulado} já tinha, "
                                  f"{n_sem} atos fora do recorte, {n_ref} referências parciais, {n_falha} atos em falha",
                                  flush=True)
                        except Exception as e:
                            total["erro"] += 1
                            falhas.write(json.dumps({"assoc": slug, "fonte": link, "erro": str(e)}, ensure_ascii=False) + "\n")
                            falhas.flush()
                            print(f"{slug}: edição falhou: {str(e)[:120]}", flush=True)
                except Exception as e:
                    total["erro"] += 1
                    falhas.write(json.dumps({"assoc": slug, "erro": str(e)}, ensure_ascii=False) + "\n")
                    falhas.flush()
                    print(f"{slug}: calendário falhou: {str(e)[:120]}", flush=True)
        print("FIM PARCIAL" if total["erro"] else "FIM", total, flush=True)
        return 1 if total["erro"] else 0


def main():
    return ColetorMunicipal().rodar()


if __name__ == "__main__":
    sys.exit(main())
