"""O que os coletores federais têm em comum ao pôr os campos de `copia_original` no cabeçalho."""
import json

import copia_original
from comum import com_campos_da_copia


def campos(dados, md, nome_fonte):
    """Envia o original de federal/<pasta>/<ano>/<norma>.md e devolve os campos `arquivo_*`."""
    pasta, ano = str(md).split("/")[-3:-1]
    return copia_original.campos(dados, "federal", pasta, ano, nome_fonte)


def linhas(campos_da_copia):
    return [f"{chave}: {json.dumps(valor, ensure_ascii=False)}" for chave, valor in campos_da_copia]


def com_campos(meta, campos_da_copia):
    """`comum.com_campos_da_copia` para os cabeçalhos montados em dict."""
    return dict(com_campos_da_copia(list(meta.items()), campos_da_copia))


def cabecalho_rsf(meta, campos_da_copia):
    """Front matter dos coletores de RSF: tudo como texto, menos o que veio de `copia_original`."""
    copia = dict(campos_da_copia)
    corpo = "".join(f"{k}: {'null' if v is None else json.dumps(v if k in copia else str(v), ensure_ascii=False)}\n"
                    for k, v in com_campos(meta, campos_da_copia).items())
    return "---\n" + corpo + "---\n"
