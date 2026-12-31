"""Vocabulário de tipos de norma e a forma das suas chaves. Sem rede nem escrita."""
import re

# Vocabulário canônico de tipos de norma. Cada fonte nomeia o mesmo instrumento à sua maneira
# ("LEI ORDINARIA", "Lei", "Lei ordinária"); aqui tudo converge para um par (pasta, tipo).
# Instrumentos que a fonte distingue de verdade (lei promulgada, decreto-lei complementar,
# lei orgânica) continuam separados. `scripts/normalizar.py` aplica o mesmo mapa ao acervo já
# gravado — os dois precisam concordar.
CANONICO = {
    "constituicao estadual": ("constituicao", "Constituição Estadual"),
    "constituicao do estado": ("constituicao", "Constituição Estadual"),
    "emenda constitucional": ("emendas-constitucionais", "Emenda Constitucional"),
    "emenda a constituicao": ("emendas-constitucionais", "Emenda Constitucional"),
    "emenda a constituicao estadual": ("emendas-constitucionais", "Emenda Constitucional"),
    "emenda a ce": ("emendas-constitucionais", "Emenda Constitucional"),
    "lei": ("leis-ordinarias", "Lei Ordinária"),
    "lei ordinaria": ("leis-ordinarias", "Lei Ordinária"),
    "lei nao numerada": ("leis-ordinarias", "Lei Ordinária"),
    "lei complementar": ("leis-complementares", "Lei Complementar"),
    "lei complementar consolidada": ("leis-complementares", "Lei Complementar"),
    "lei delegada": ("leis-delegadas", "Lei Delegada"),
    "lei constitucional": ("leis-constitucionais", "Lei Constitucional"),
    "lei promulgada": ("leis-promulgadas", "Lei Promulgada"),
    "lei ordinaria promulgada": ("leis-promulgadas", "Lei Promulgada"),
    "decreto lei": ("decretos-lei", "Decreto-Lei"),
    "decreto lei complementar": ("decretos-lei-complementares", "Decreto-Lei Complementar"),
    "lei organica": ("lei-organica", "Lei Orgânica"),
    "emenda a lei organica": ("emendas-lei-organica", "Emenda à Lei Orgânica"),
    "emenda constitucional de revisao": ("emendas-constitucionais", "Emenda Constitucional de Revisão"),
    # Executivo e Congresso: tipos que entraram com a esfera federal completa
    "decreto": ("decretos", "Decreto"),
    "decreto numerado": ("decretos", "Decreto"),
    "decreto executivo": ("decretos", "Decreto"),
    "decreto do executivo": ("decretos", "Decreto"),
    "decreto nao numerado": ("decretos-nao-numerados", "Decreto (não numerado)"),
    "decreto legislativo": ("decretos-legislativos", "Decreto Legislativo"),
    "decreto do poder legislativo": ("decretos-legislativos", "Decreto do Poder Legislativo"),
    "medida provisoria": ("medidas-provisorias", "Medida Provisória"),
    "resolucao do senado federal": ("resolucoes-senado", "Resolução do Senado Federal"),
    "resolucao da camara dos deputados": ("resolucoes-camara", "Resolução da Câmara dos Deputados"),
    "resolucao do congresso nacional": ("resolucoes-congresso", "Resolução do Congresso Nacional"),
    "resolucao da revisao constitucional": ("resolucoes-congresso", "Resolução da Revisão Constitucional"),
    "regimento interno": ("regimentos", "Regimento Interno"),
    # infralegal e jurisprudência: o vocabulário já fica fechado antes de os raspadores chegarem,
    # para que nenhuma fonte nova invente uma grafia própria (ver scripts/plano.py)
    "resolucao": ("resolucoes", "Resolução"),
    "resolucao normativa": ("resolucoes", "Resolução"),
    # como as Assembleias do AM e de outras nomeiam a resolução da própria Casa
    "resolucao legislativa": ("resolucoes", "Resolução"),
    "resolucao da assembleia": ("resolucoes", "Resolução"),
    "resolucao de plenario": ("resolucoes", "Resolução"),
    "resolucao de mesa": ("resolucoes", "Resolução"),
    "regimento interno resolucao 08 2023": ("regimentos", "Regimento Interno"),
    "resolucao da diretoria colegiada": ("resolucoes", "Resolução da Diretoria Colegiada"),
    "deliberacao": ("deliberacoes", "Deliberação"),
    "portaria": ("portarias", "Portaria"),
    "instrucao normativa": ("instrucoes-normativas", "Instrução Normativa"),
    "circular": ("circulares", "Circular"),
    "parecer normativo": ("pareceres-normativos", "Parecer Normativo"),
    "provimento": ("provimentos", "Provimento"),
    "norma regulamentadora": ("normas-regulamentadoras", "Norma Regulamentadora"),
    "solucao de consulta": ("solucoes-de-consulta", "Solução de Consulta"),
    "ato normativo": ("atos-normativos", "Ato Normativo"),
    "recomendacao": ("recomendacoes", "Recomendação"),
    "ato declaratorio interpretativo": ("atos-declaratorios", "Ato Declaratório Interpretativo"),
    "ato declaratorio normativo": ("atos-declaratorios", "Ato Declaratório Normativo"),
    "convenio icms": ("convenios", "Convênio ICMS"),
    "protocolo icms": ("protocolos", "Protocolo ICMS"),
    "ajuste sinief": ("ajustes-sinief", "Ajuste SINIEF"),
    "sumula": ("sumulas", "Súmula"),
    "sumula vinculante": ("sumulas-vinculantes", "Súmula Vinculante"),
    "tratado": ("tratados", "Tratado"),
    "convencao": ("tratados", "Convenção"),
}
_ACENTOS = str.maketrans("áàâãäéèêëíìîïóòôõöúùûüçÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇ",
                         "aaaaaeeeeiiiiooooouuuucAAAAAEEEEIIIIOOOOOUUUUC")


def normalizar_chave(s):
    """Minúsculas, sem acento e com um espaço entre palavras — a forma das chaves de CANONICO."""
    return re.sub(r"[^a-z0-9]+", " ", (s or "").translate(_ACENTOS).lower()).strip()

# chaves na forma de normalizar_chave
MESES = {m: i + 1 for i, m in enumerate(
    "janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split())}
