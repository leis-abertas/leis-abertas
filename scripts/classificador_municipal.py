"""Tudo o que decide o resultado da classificação de uma edição de diário municipal.

Só usa a biblioteca padrão e os módulos de `ARQUIVOS`, sem rede nem escrita: o `CLASSIFICADOR_SHA` é o
SHA-256 desses arquivos, e uma mudança neles faz as normas já gravadas pedirem reconciliação.
O que não decide o resultado (rede, calendário, caminho, cabeçalho) fica em `baixar_municipal`.
"""
import datetime as dt
import hashlib
import re
from dataclasses import dataclass, replace
from pathlib import Path
from typing import NamedTuple

import data_do_corpo
import data_extenso
import vocabulario
from vocabulario import CANONICO, MESES, normalizar_chave

ARQUIVOS = (Path(__file__), *(Path(m.__file__) for m in (vocabulario, data_extenso, data_do_corpo)))
CLASSIFICADOR_SHA = hashlib.sha256(b"".join(arquivo.read_bytes() for arquivo in ARQUIVOS)).hexdigest()

PENDENTE = "cabeçalho normativo não reconhecido; revisão obrigatória"
SEM_MUNICIPIO = "norma sem cabeçalho municipal confirmado"
FORA_DO_CADASTRO = "município sem correspondência exata no cadastro IBGE da UF"
SEM_ANO = "ano da norma não determinado na epígrafe; exige revisão da assinatura"
DATA_DIVERGE = "data do texto diverge da epígrafe; exige revisão"

UFS = {
    "acre": "AC", "alagoas": "AL", "amapa": "AP", "amazonas": "AM", "bahia": "BA", "ceara": "CE",
    "distrito federal": "DF", "espirito santo": "ES", "goias": "GO", "maranhao": "MA",
    "mato grosso": "MT", "mato grosso do sul": "MS", "minas gerais": "MG", "para": "PA",
    "paraiba": "PB", "parana": "PR", "pernambuco": "PE", "piaui": "PI", "rio de janeiro": "RJ",
    "rio grande do norte": "RN", "rio grande do sul": "RS", "rondonia": "RO", "roraima": "RR",
    "santa catarina": "SC", "sao paulo": "SP", "sergipe": "SE", "tocantins": "TO",
}

# Só o que é norma. A edição municipal é dominada por extrato de contrato, aviso de licitação,
# portaria de nomeação e resultado de concurso — nenhum deles é norma de caráter geral.
TIPOS = [
    (re.compile(r"^LEI\s+COMPLEMENTAR\s+N", re.I), "lei complementar"),
    (re.compile(r"^LEI\s+ORG[ÂA]NICA", re.I), "lei organica"),
    (re.compile(r"^EMENDA\s+[ÀA]\s+LEI\s+ORG[ÂA]NICA", re.I), "emenda a lei organica"),
    (re.compile(r"^LEI\s+(?:(?:MUNICIPAL|ORDIN[ÁA]RIA)\s+)?N", re.I), "lei ordinaria"),
    (re.compile(r"^DECRETO\s+LEGISLATIVO\s+N", re.I), "decreto legislativo"),
    (re.compile(r"^RESOLU[ÇC][ÃA]O\s+N", re.I), "resolucao"),
    (re.compile(r"^DECRETO\s+(?:MUNICIPAL\s+)?N", re.I), "decreto"),
]

CODIGO = re.compile(r"^Código Identificador:\s*(\w+)\s*$", re.M)
# Os cabeçalhos variam por diário: "ESTADO DE MINAS GERAIS", "ESTADO DO RIO GRANDE DO SUL",
# "ESTADO DA BAHIA"; e "PREFEITURA MUNICIPAL DO CARPINA" ao lado de "MUNICÍPIO DE ALEXÂNIA-GO".
# A preposição entra como D[AEO]S? e o nome do estado é validado contra UFS — assim uma linha que
# só começa igual ("ESTADO DE GOIÁS, E A EMPRESA...") não vira cabeçalho.
ENTIDADE = re.compile(r"^(?:PREFEITURA\s+DO\s+MUNIC[ÍI]PIO|PREFEITURA\s+MUNICIPAL|PREFEITURA|MUNIC[ÍI]PIO|C[ÂA]MARA\s+MUNICIPAL"
                      r"|C[ÂA]MARA|GOVERNO\s+MUNICIPAL)\s+D[AEO]S?\s+(.+?)\s*$", re.M)
ESTADO = re.compile(r"^ESTADO\s+D[AEO]S?\s+(.+?)\s*$", re.M)
# "ALEXÂNIA-GO", "SÃO PAULO/SP": a sigla do estado no fim do nome do município
SUFIXO_UF = re.compile(r"\s*[-/]\s*[A-Z]{2}\s*$")
NUMERO = re.compile(r"\bN[.ºo°\s]{0,4}(\d[\d.]*)", re.I)
DATA_EXTENSO = re.compile(r"(\d{1,2})\s+DE\s+([A-ZÀ-Ÿa-zà-ÿ]+)\s+DE\s+(\d{4})", re.I)
DATA_BARRA = re.compile(r"\b(\d{1,4})\s*/\s*(\d{4})\b")

# "DECRETO N 210-2026": o ano grudado no número, no fim da epígrafe
ANO_NO_SUFIXO = re.compile(r"\bN[.ºo°\s]{0,4}\d[\d.]*-((?:19|20)\d{2})\.?$", re.I)
SO_A_DATA = re.compile(r"\d{1,2}\s+DE\s+[A-ZÀ-Ÿa-zà-ÿ]+\s+DE\s+\d{4}[.,]?", re.I)
# "Decreto n° 210/2026 de 15/10/2026": o título repetido abaixo da epígrafe
TITULO_REPETIDO = re.compile(r"(?:LEI|DECRETO|RESOLU[ÇC][ÃA]O)[A-ZÀ-Ÿa-zà-ÿ\s]*?\bN[.ºo°\s]{0,4}(\d[\d.]*)/(\d{4})"
                             r"(?:\s+DE\s+\d{1,2}/\d{1,2}/(\d{4}))?\.?", re.I)
# Onde acaba o topo do ato, em que o título pode se repetir
LINHAS_DO_TOPO = 8
FIM_DO_TOPO = re.compile(r"^(?:Art\.|(?:CONSIDERANDO|RESOLVE|DECRETA|O\s+PREFEITO)\b)", re.I)


def chaves_municipio(nome):
    nome = re.sub(r"['’‘´ʼ]\s*", "'", nome)
    formas = {nome, nome.replace("'", "")}
    # Grafia expandida dos nomes oficiais D'Oeste encontrada nos próprios diários.
    formas.add(re.sub(r"\bD'OESTE\b", "DO OESTE", nome, flags=re.I))
    return {normalizar_chave(x) for x in formas}


def cadastro_por_uf(registros):
    """{UF: {chave: NOME OFICIAL}} a partir dos registros de municípios do IBGE."""
    cadastro = {}
    for registro in registros:
        regiao = registro.get("microrregiao")
        uf = regiao["mesorregiao"]["UF"]["sigla"] if regiao else registro["regiao-imediata"]["regiao-intermediaria"]["UF"]["sigla"]
        for chave in chaves_municipio(registro["nome"]):
            nomes = cadastro.setdefault(uf, {})
            if chave in nomes and nomes[chave] != registro["nome"].upper():
                raise RuntimeError("alias IBGE ambíguo: " + chave)
            nomes[chave] = registro["nome"].upper()
    return cadastro


def municipio_oficial(municipios, uf, candidato, prefixo=False):
    nomes = municipios.get(uf, {})
    chaves = chaves_municipio(SUFIXO_UF.sub("", candidato))
    encontrados = {nomes[c] for c in chaves if c in nomes}
    if len(encontrados) == 1:
        return encontrados.pop()
    chave = max(chaves, key=len)
    if prefixo:
        candidatos = [n for n in nomes if chave.startswith(n + " ")]
        if candidatos:
            return nomes[max(candidatos, key=len)]
    return None


# "CÂMARA MUNICIPAL DE VEREADORES DE Y": o que vem depois de "VEREADORES" é que nomeia o município.
VEREADORES = re.compile(r"^VEREADORES\b(?:\s+D[AEO]S?\b(?:\s+(?:MUNIC[ÍI]PIO|CIDADE)\s+D[AEO]S?\b)?)?\s*", re.I)


# Num ato sem epígrafe, o cabeçalho de seção é "ESTADO DE …" seguido da entidade, no começo do ato.
LINHAS_DO_INICIO = 4
LINHAS_ENTRE_ESTADO_E_ENTIDADE = 2


def e_linha_de_estado(linha):
    """O nome tem de ser de um estado: "ESTADO DE CALAMIDADE PÚBLICA" não abre seção."""
    estado = ESTADO.match(linha)
    return bool(estado) and normalizar_chave(estado.group(1)) in UFS


def sem_expediente(linhas):
    """O primeiro ato da edição traz antes a capa e a diretoria do diário."""
    for i, linha in enumerate(linhas):
        if e_linha_de_estado(linha):
            return linhas[i:]
    return linhas


def cabecalhos_de_secao(linhas):
    """Só os pares de estado e entidade: uma entidade sozinha numa linha do corpo não conta."""
    indices = set()
    for i, linha in enumerate(linhas):
        estados = [j for j in range(max(0, i - LINHAS_ENTRE_ESTADO_E_ENTIDADE), i) if e_linha_de_estado(linhas[j])]
        if estados and ENTIDADE.match(linha):
            # sem repetir linhas: a entidade e a câmara abaixo dela formam um trecho só
            indices.update(estados, range(i, min(i + 2, len(linhas))))
    return "\n".join(linhas[i] for i in sorted(indices))


def cabecalho_no_inicio(linhas):
    if linhas and (e_linha_de_estado(linhas[0]) or ENTIDADE.match(linhas[0])):
        return cabecalhos_de_secao(linhas[:LINHAS_DO_INICIO])
    return ""


def uf_do_cabecalho(uf, cabecalho):
    for e in ESTADO.finditer(cabecalho):
        uf = UFS.get(normalizar_chave(e.group(1))) or uf
    return uf


def abre_a_secao(acima):
    """Depois do último estado não vem nenhuma entidade: não há município de cima a manter."""
    for linha in reversed(acima.split("\n")):
        if ENTIDADE.match(linha.strip()):
            return False
        if e_linha_de_estado(linha.strip()):
            return True
    return False


def municipios_do_cabecalho(uf, cabecalho, municipios):
    """O município de cada entidade do trecho, na ordem; None quando não está no cadastro."""
    for e in ENTIDADE.finditer(cabecalho):
        candidato = e.group(1)
        proxima = cabecalho[e.end():].lstrip("\n").split("\n", 1)[0].strip()
        juntas = VEREADORES.sub("", candidato + " " + proxima)
        nome = municipio_oficial(municipios, uf, juntas) if proxima else None
        nome = nome or municipio_oficial(municipios, uf, VEREADORES.sub("", candidato), prefixo=True)
        # a câmara que não diz o município não desmente a entidade de cima
        if nome or candidato.upper() != "VEREADORES" or abre_a_secao(cabecalho[:e.start()]):
            yield nome


def atos(texto, municipios):
    """Divide a edição em atos, carregando a UF e o município da seção corrente.

    Um par de estado e entidade no meio de um ato sem epígrafe, com outro município, deixa a seção
    em dúvida: até o próximo cabeçalho, nenhum município é atribuído.
    """
    uf = municipio = None
    em_duvida = False
    pos = 0
    for m in CODIGO.finditer(texto):
        bloco = texto[pos:m.start()]
        pos = m.end()
        # Uma citação dentro da própria norma não pode mudar o município da seção.
        titulo, _, inicio = epigrafe(bloco)
        linhas = [linha.strip() for linha in bloco.split("\n") if linha.strip()]
        primeiro_ato = m.start() == len(bloco)
        cabecalho = bloco[:inicio] if titulo else cabecalho_no_inicio(sem_expediente(linhas) if primeiro_ato else linhas)
        uf = uf_do_cabecalho(uf, cabecalho)
        for municipio in municipios_do_cabecalho(uf, cabecalho, municipios):
            em_duvida = False
        if not titulo:
            no_corpo = municipios_do_cabecalho(uf, cabecalhos_de_secao(linhas), municipios)
            em_duvida = em_duvida or any(outro != municipio for outro in no_corpo)
        yield uf, None if em_duvida else municipio, bloco, m.group(1)


# Só a portaria sozinha na linha: "PORTARIA Nº. 260/2022- MDR" é citação na ementa de outro ato.
PORTARIA_SOZINHA = re.compile(r"PORTARIA\s+N[.ºo°\s]{0,4}\d[\d.]*/\d{4}", re.I)
# shortcut: sem RESOLVE, CONSIDERANDO ou Art. antes, uma norma real abaixo de uma linha terminada em "E" some sem
# registro; delimitar melhor a ementa se aparecer em edição real.
FIM_DA_EMENTA = re.compile(r"(?:RESOLVE\b|CONSIDERANDO\b|Art\.)", re.I)


def citacao_em_ementa_de_portaria(linhas, indice):
    """A linha continua uma frase da ementa de uma portaria, e não abre uma norma."""
    anteriores = [linha.strip() for linha in linhas[:indice] if linha.strip()]
    # Em minúsculas: a ementa é toda em caixa alta, e "NA" também pede complemento.
    if not anteriores or not termina_no_meio_da_frase(anteriores[-1].lower()):
        return False
    for linha in reversed(anteriores):
        if FIM_DA_EMENTA.match(linha):
            return False
        if PORTARIA_SOZINHA.fullmatch(linha):
            return True
    return False


def linha_epigrafe(linhas, indice):
    linha = linhas[indice].strip()
    if re.search(r"\bDE(?:\s+\d{1,2}(?:\s+DE)?)?$", linha, re.I) and indice + 1 < len(linhas):
        continuacao = linhas[indice + 1].strip()
        if re.fullmatch(r"(?:\d{1,2}\s+DE\s+)?(?:[A-ZÀ-Ÿa-zà-ÿ]+\s+DE\s+)?\d{4}[.,]?", continuacao, re.I):
            linha += " " + continuacao
    return linha


def epigrafe_contextual(linhas, indice):
    linha=linhas[indice].strip()
    if not re.fullmatch(r"LEI(?:\s+(?:MUNICIPAL|ORDIN[ÁA]RIA|COMPLEMENTAR))?\s+N[.ºo°\s]{0,4}\d[\d.]*/\d{4}(?:[-/][A-Z]+)?[.]?",linha,re.I):
        return False
    anterior="\n".join(linhas[:indice])
    if re.search(r"^\s*(?:PORTARIA|AVISO|CONTRATO|CONSIDERANDO|RESOLVE|Art\.)\b",anterior,re.M|re.I):
        return False
    abertura=" ".join(linhas[indice+1:indice+18])
    return bool(re.search(r"\bsanciono\b",abertura,re.I) and re.search(r"\bArt\.\s*1[º°.]?\b",abertura,re.I))


def epigrafe(bloco):
    """Epígrafe e posição original; repetições próprias podem completar seus metadados."""
    pos = 0
    linhas = bloco.split("\n")
    for indice, bruta in enumerate(linhas):
        linha = linha_epigrafe(linhas, indice)
        if (6 <= len(linha) <= 200 and (e_epigrafe(linha) or epigrafe_contextual(linhas, indice))
                and not citacao_quebrada(linhas, indice)):
            for padrao, chave in TIPOS:
                if padrao.match(linha):
                    numero = NUMERO.search(linha)
                    if numero and not DATA_EXTENSO.search(linha):
                        for proximo in range(indice + 1, min(indice + 1 + LINHAS_DO_TOPO, len(linhas))):
                            repetida = linha_epigrafe(linhas, proximo)
                            if FIM_DO_TOPO.match(repetida):
                                break
                            outro = NUMERO.search(repetida)
                            if (padrao.match(repetida) and outro
                                    and outro.group(1).replace(".", "") == numero.group(1).replace(".", "")
                                    and DATA_EXTENSO.search(repetida) and e_epigrafe(repetida)):
                                return repetida, chave, pos
                    return linha, chave, pos
        pos += len(bruta) + 1
    return None, None, 0


# Palavras que pedem complemento: a linha que termina numa delas continua na seguinte. Só em
# minúsculas, para um cabeçalho em caixa alta terminado em "E" ou "DE" não valer como frase.
PEDEM_COMPLEMENTO = frozenset("a o as os à ao às aos de da do das dos em na no nas nos pela pelo pelas pelos "
                              "com por e ou conforme".split())
# A vírgula só vale depois de número ("nº 1058/2004,"): nome e cargo também terminam em vírgula.
NUMERO_COM_VIRGULA = re.compile(r"\d,\s*$")
# "eu sanciono a" é seguida pelo título da própria norma, e não por uma citação.
ANUNCIA_A_NORMA = re.compile(r"\b(?:sanciono|sanciona|promulgo|promulga|aprovou|decreto|decreta|baixo|baixa)\s+[ao]\s*$", re.I)
# Em caixa alta só estas: "DE" e "E" terminam cabeçalho, e "A" e "O" rotulam quadra e anexo.
PEDEM_COMPLEMENTO_EM_CAIXA_ALTA = frozenset("DA DO DAS DOS NA NO NAS NOS AO AOS À ÀS PELA PELO PELAS PELOS "
                                            "CONFORME".split())
# "A" sozinha rotula quadra, mas "COM A" e "CONFORME A" pedem complemento.
PREPOSICAO_E_ARTIGO = re.compile(r"\b(?:COM|CONFORME)\s+A$")
# Quem decreta ou sanciona é norma: se a epígrafe falta, a citação descartada não pode sumir sem registro.
# "D E C R E T A" sai espaçado em muitos diários; "sanciona" e "promulga" também aparecem em prosa de contrato.
VERBOS_DE_NORMA = r"\b(?:d\s*e\s*c\s*r\s*e\s*t\s*a|sanciono|promulgo|(?:sanciona|promulga)\s+[ao]\s+seguinte)\b"
TEXTO_DE_NORMA = re.compile(VERBOS_DE_NORMA + r"|\bDECRETO\s*:", re.I)
# o artigo e o "resolve" só abrem uma norma na posição de abertura, e não no meio de uma frase
ABRE_A_NORMA = re.compile(VERBOS_DE_NORMA + r"|\bresolve\s*(?::|$)|^\s*Art(?:igo|\.)?\s*1(?!\.?\d)", re.I | re.M)


ARTIGO_PRIMEIRO = re.compile(r"^\s*Art(?:igo|\.)?\s*1(?!\.?\d)", re.I | re.M)
# atos que citam leis e também se dividem em artigos, sem serem norma
ATO_QUE_NAO_E_NORMA = re.compile(r"^\s*(?:PORT\.|(?:PORTARIA|EXTRATO|EDITAL|AVISO|CONTRATO)\b)", re.I | re.M)


def citacao_suspeita(linhas, indice):
    """Com forma de epígrafe e artigos abaixo, a linha descartada como citação pode ser a epígrafe de uma norma."""
    return (e_epigrafe(linha_epigrafe(linhas, indice))
            and bool(ARTIGO_PRIMEIRO.search("\n".join(linhas[indice + 1:])))
            and not ATO_QUE_NAO_E_NORMA.search("\n".join(linhas[:indice])))


def citacao_quebrada(linhas, indice):
    """A linha continua a frase da linha de cima, e não abre uma norma."""
    return continua_a_frase(linhas, indice) or citacao_em_ementa_de_portaria(linhas, indice)


def continua_a_frase(linhas, indice):
    """Só a linha imediatamente anterior conta: uma linha em branco encerra a frase."""
    # shortcut: a citação descartada só fica registrada com TEXTO_DE_NORMA ou pela citacao_suspeita; norma sem
    # "Art. 1º" no começo de uma linha ainda some sem registro. Ampliar se uma sumir assim.
    anterior = linhas[indice - 1].strip() if indice else ""
    if not anterior or ANUNCIA_A_NORMA.search(anterior):
        return False
    if (anterior.split()[-1] in PEDEM_COMPLEMENTO | PEDEM_COMPLEMENTO_EM_CAIXA_ALTA
            or PREPOSICAO_E_ARTIGO.search(anterior)):
        return True
    return anterior.endswith(("–", "-")) and travessao_liga_a_citacao(linhas, indice)


def travessao_liga_a_citacao(linhas, indice):
    """Uma ementa também termina em travessão: a data ou a abertura de norma desmentem a citação."""
    return (not DATA_EXTENSO.search(linha_epigrafe(linhas, indice))
            and not ABRE_A_NORMA.search("\n".join(linhas[indice + 1:])))


def termina_no_meio_da_frase(linha):
    if ANUNCIA_A_NORMA.search(linha):
        return False
    palavras = linha.split()
    return bool(NUMERO_COM_VIRGULA.search(linha)) or bool(palavras) and palavras[-1] in PEDEM_COMPLEMENTO


def cabecalho_normativo_pendente(bloco):
    """A primeira linha que começa como um título de norma e não é citação quebrada na linha."""
    possiveis = re.finditer(r"^\s*((?:LEI(?:\s+(?:ORDIN[ÁA]RIA|COMPLEMENTAR|MUNICIPAL))?|DECRETO(?:\s+LEGISLATIVO)?|RESOLU[ÇC][ÃA]O|EMENDA\s+[ÀA]\s+LEI)\s+(?:N[.ºo°\s]|\d))", bloco, re.M|re.I)
    linhas = bloco.split("\n")
    e_texto_de_norma = bool(TEXTO_DE_NORMA.search(bloco))
    for possivel in possiveis:
        if cabecalho_fica_pendente(linhas, bloco.count("\n", 0, possivel.start(1)), e_texto_de_norma):
            return bloco[possivel.start(1):].splitlines()[0]
    return ""


def cabecalho_fica_pendente(linhas, indice, e_texto_de_norma):
    """Aqui a vírgula depois de número também abre a frase, o que não basta para descartar uma epígrafe."""
    frase_aberta = indice > 0 and termina_no_meio_da_frase(linhas[indice - 1])
    if e_texto_de_norma:
        # na norma, só a linha que continua a frase e não tem forma de epígrafe é descartada
        return not frase_aberta or e_epigrafe(linha_epigrafe(linhas, indice))
    if not frase_aberta and not citacao_quebrada(linhas, indice):
        return True
    return citacao_suspeita(linhas, indice)


def cobertura_bloco(bloco):
    titulo, _, inicio = epigrafe(bloco)
    cabecalho = bloco[:inicio] if titulo else bloco[:600]
    if re.search(r"^\s*ANEXO(?:\s+[ÚU]NICO|\s+[IVXLC\d]+)?\s*(?:[-–:]|$)", cabecalho, re.M|re.I):
        return "anexo; documento vinculado ao ato principal, sem contagem como nova norma"
    if re.search(r"^\s*EXTRATO\s+DE\s+(?:LEI|DECRETO|RESOLU[ÇC][ÃA]O)\b", cabecalho, re.M|re.I):
        return "extrato; texto integral e anexos externos pendentes de verificação"
    if re.search(r"^\s*(?:ERRATA|RETIFICA[ÇC][ÃA]O)\b", cabecalho, re.M|re.I):
        return "retificação; não substitui a publicação integral do ato"
    return ""


def e_epigrafe(linha):
    """Distingue a epígrafe de uma citação à mesma norma no meio de uma frase.

    O texto corrido quebra onde calha, e uma linha pode começar em "Lei Orgânica do Município e
    Constituição Federal, FAZ SABER que" — que casa com o padrão de tipo mas não é epígrafe
    nenhuma. Duas exigências separam uma coisa da outra: a epígrafe municipal é escrita em caixa
    alta, e traz o número da norma. A lei orgânica é a exceção ao número, porque não tem; dela se
    exige, em troca, que a linha seja curta — citação costuma continuar a frase.
    """
    if linha != linha.upper():
        # Certos diários mantêm LEI em caixa alta e escrevem somente a data em caixa mista.
        # A frase deve encerrar na data, para não aceitar citações dentro de portarias.
        if (not re.match(r"^(?:LEI|DECRETO|RESOLUÇÃO)\s+", linha)
                or not NUMERO.search(linha)
                or not DATA_EXTENSO.search(linha)
                or not re.search(r"\b\d{4}[.,\s]*$", linha)):
            return False
    if NUMERO.search(linha) or DATA_BARRA.search(linha):
        return True
    return len(linha) <= 60 and not linha.rstrip().endswith((",", ";", ":", "E", "QUE", "DO", "DE"))


def data_da_epigrafe(linha, ano_padrao):
    m = DATA_EXTENSO.search(linha)
    if m:
        mes = MESES.get(normalizar_chave(m.group(2)))
        if mes:
            return f"{int(m.group(3)):04d}-{mes:02d}-{int(m.group(1)):02d}"
    # "LEI MUNICIPAL Nº 4120/2026": só o ano é afirmado pela fonte
    m = DATA_BARRA.search(linha)
    if m and 1800 <= int(m.group(2)) <= ano_padrao:
        return ""
    return ""


@dataclass(frozen=True)
class Norma:
    """Os campos calculados de um ato que vira arquivo."""
    municipio: str
    pasta: str
    tipo_nome: str
    numero: str
    data: str
    ano: str
    data_na_fonte: str
    observacao_data: str
    corpo: str


@dataclass(frozen=True)
class Ato:
    """A decisão sobre um ato. No máximo um entre `cobertura` (referência parcial), `erro` e
    `norma` vem preenchido; nenhum deles quer dizer que o ato não é norma."""
    codigo: str
    uf: str | None
    municipio: str | None
    bloco: str
    titulo: str | None
    tipo: str | None
    inicio: int
    cobertura: str = ""
    erro: str = ""
    cabecalho: str = ""
    norma: Norma | None = None

    @property
    def numero(self):
        return numero_da_epigrafe(self.titulo)


def numero_da_epigrafe(titulo):
    numero = NUMERO.search(titulo or "")
    return numero.group(1).replace(".", "") if numero else ""


def assinaturas(corpo):
    """As datas por extenso em posição de assinatura, na segunda metade do ato."""
    for assinatura in DATA_EXTENSO.finditer(corpo):
        prefixo = corpo[max(0, assinatura.start() - 80):assinatura.start()]
        if assinatura.start() >= len(corpo) / 2 and re.search(r"(?:\bEm|,)\s*$", prefixo, re.I):
            yield assinatura


def data_da_assinatura(corpo, data_edicao):
    """A última data de assinatura que não passa da publicação."""
    data = ""
    for assinatura in assinaturas(corpo):
        candidata = data_da_epigrafe(assinatura.group(0), data_edicao.year)
        try:
            if candidata and dt.date.fromisoformat(candidata) <= data_edicao:
                data = candidata
        except ValueError:
            pass
    return data


def data_do_ato(titulo, corpo, data_edicao):
    """(data, data_na_fonte, observacao_data): uma data inválida na epígrafe é substituída."""
    data = data_da_epigrafe(titulo, data_edicao.year)
    if not data:
        return "", "", ""
    try:
        invalida = dt.date.fromisoformat(data) > data_edicao
    except ValueError:
        invalida = True
    if not invalida:
        return data, "", ""
    assinada = data_da_assinatura(corpo, data_edicao)
    observacao = "Data da epígrafe posterior à publicação ou inválida; " + (
        "data registrada conforme assinatura no corpo." if assinada else "data não determinada.")
    return assinada, data, observacao


def ano_do_ato(titulo, data, data_na_fonte):
    if data:
        return data[:4]
    ano_citado = re.search(r"/(?:[A-Z.-]+/)*(\d{4})\b", titulo, re.I)
    return ano_citado.group(1) if ano_citado else data_na_fonte[:4]


def ultima_assinatura(corpo):
    """A última assinatura, mesmo posterior à publicação: serve para acusar divergência."""
    return next(reversed(list(assinaturas(corpo))), None)


def epigrafe_com_data(titulo, corpo):
    """A epígrafe sem data nem /ano, completada pela linha de baixo quando ela é só uma data."""
    if DATA_EXTENSO.search(titulo) or ano_do_ato(titulo, "", ""):
        return titulo
    abaixo = next((linha.strip() for linha in corpo.split("\n")[1:] if linha.strip()), "")
    return f"{titulo} {abaixo}" if SO_A_DATA.fullmatch(abaixo) else titulo


def anos_do_titulo_repetido(numero, corpo):
    linhas = [linha.strip() for linha in corpo.split("\n")[1:] if linha.strip()]
    for linha in linhas[:LINHAS_DO_TOPO]:
        if FIM_DO_TOPO.match(linha):
            return
        repetido = TITULO_REPETIDO.fullmatch(linha)
        if repetido and repetido.group(1).replace(".", "") == numero:
            yield from filter(None, repetido.groups()[1:])


def anos_do_texto(titulo, corpo, data):
    """Os anos que o ato afirma fora do sufixo da epígrafe."""
    anos = set(anos_do_titulo_repetido(numero_da_epigrafe(titulo), corpo))
    assinada = ultima_assinatura(corpo)
    if assinada:
        anos.add(assinada.group(3))
    if data:
        anos.add(data[:4])
    return anos


def data_ilegivel_pela_assinatura(epigrafe_datada, corpo, data_edicao):
    """(data, erro) da epígrafe com mês ilegível ("FEVEIRO"): vale a assinatura de mesmo dia e ano."""
    lida = DATA_EXTENSO.search(epigrafe_datada)
    assinada = ultima_assinatura(corpo)
    if not lida or normalizar_chave(lida.group(2)) in MESES or not assinada:
        return "", ""
    if (int(lida.group(1)), lida.group(3)) != (int(assinada.group(1)), assinada.group(3)):
        return "", DATA_DIVERGE
    data = data_da_epigrafe(assinada.group(0), data_edicao.year)
    if not data:
        return "", ""
    try:
        posterior = dt.date.fromisoformat(data) > data_edicao
    except ValueError:
        posterior = True
    return ("", DATA_DIVERGE) if posterior else (data, "")


# a data do título continua na linha de baixo: "DE 15 DE", "DE 29 DE DEZEMBRO", "PORTO VELHO, 06"
DATA_PELA_METADE = re.compile(r"(?:\bDE|\b\d{1,2}\s+DE\s+[A-ZÇ]+|,\s*\d{1,2})$", re.I)


DIA_NA_EPIGRAFE = re.compile(rf"\b\d{{1,2}}/\d{{1,2}}/\d{{4}}|{DATA_EXTENSO.pattern}", re.I)
# mais de uma no título quer dizer que ele cita outra norma, e a data pode ser a dela
NOME_DE_NORMA = re.compile(r"\b(?:LEI|DECRETO|RESOLU[ÇC][ÃA]O|PORTARIA|EMENDA)\b", re.I)


def data_da_epigrafe_quebrada(titulo, corpo):
    """A data que começa no título e termina na linha seguinte; a citada depois na ementa não conta."""
    linhas = [linha.strip() for linha in corpo.split("\n") if linha.strip()]
    cita_outra = len(NOME_DE_NORMA.findall(titulo)) > 1
    if len(linhas) < 2 or cita_outra or not DATA_PELA_METADE.search(titulo):
        return ""
    junto = f"{titulo} {linhas[1]}"
    achado = DATA_EXTENSO.search(junto)
    if not achado or achado.start() >= len(titulo):
        return ""
    return data_da_epigrafe(achado.group(0), 0)


def data_sem_epigrafe(titulo, corpo, data_edicao, ano):
    """Só completa: uma data que não existe, de outro ano ou posterior à publicação não vale."""
    data = data_da_epigrafe_quebrada(titulo, corpo)
    # a epígrafe que traz o dia, mesmo ilegível, não é contrariada pelo corpo
    if not data and not DIA_NA_EPIGRAFE.search(titulo):
        data = data_do_corpo.data_do_corpo(corpo)
    try:
        lida = dt.date.fromisoformat(data)
    except ValueError:
        return ""
    return data if str(lida.year) == ano and lida <= data_edicao else ""


class Datacao(NamedTuple):
    data: str
    data_na_fonte: str
    observacao_data: str
    ano: str
    erro: str


def datar(titulo, corpo, data_edicao):
    epigrafe_datada = epigrafe_com_data(titulo, corpo)
    data, data_na_fonte, observacao = data_do_ato(epigrafe_datada, corpo, data_edicao)
    erro = ""
    if not data and not data_na_fonte:
        data, erro = data_ilegivel_pela_assinatura(epigrafe_datada, corpo, data_edicao)
    ano = ano_do_ato(titulo, data, data_na_fonte)
    sufixo = ANO_NO_SUFIXO.search(titulo)
    if sufixo and not DATA_EXTENSO.search(titulo) and int(sufixo.group(1)) <= data_edicao.year:
        ano = sufixo.group(1)
        if anos_do_texto(titulo, corpo, data or data_na_fonte) - {ano}:
            erro = DATA_DIVERGE
    erro = erro or ("" if ano else SEM_ANO)
    if not erro and not data and not data_na_fonte:
        data = data_sem_epigrafe(titulo, corpo, data_edicao, ano)
    return Datacao(data, data_na_fonte, observacao, ano, erro)


def decidir(uf, municipio, bloco, codigo, municipios, data_edicao):
    """A ordem das decisões: referência parcial, sem norma, erro, norma."""
    titulo, tipo, inicio = epigrafe(bloco)
    ato = Ato(codigo, uf, municipio, bloco, titulo, tipo, inicio)
    cobertura = cobertura_bloco(bloco)
    if cobertura:
        return replace(ato, cobertura=cobertura)
    if not titulo:
        cabecalho = cabecalho_normativo_pendente(bloco)
        return replace(ato, erro=PENDENTE, cabecalho=cabecalho) if cabecalho else ato
    if not uf or not municipio:
        return replace(ato, erro=SEM_MUNICIPIO)
    oficial = municipio_oficial(municipios, uf, municipio)
    if not oficial:
        return replace(ato, erro=FORA_DO_CADASTRO)
    corpo = bloco[inicio:]
    datacao = datar(titulo, corpo, data_edicao)
    if datacao.erro:
        return replace(ato, erro=datacao.erro)
    pasta, tipo_nome = CANONICO[tipo]
    return replace(ato, norma=Norma(oficial, pasta, tipo_nome, ato.numero, datacao.data, datacao.ano,
                                    datacao.data_na_fonte, datacao.observacao_data,
                                    re.sub(r"\n{3,}", "\n\n", corpo.strip())))


def classificar(texto, municipios, data_edicao):
    """Um `Ato` por "Código Identificador" da edição, na ordem do texto."""
    for uf, municipio, bloco, codigo in atos(texto, municipios):
        yield decidir(uf, municipio, bloco, codigo, municipios, data_edicao)
