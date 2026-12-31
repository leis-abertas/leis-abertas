"""Compara uma norma publicada com a gerada de novo, separando o que é só impressão da coleta."""
import difflib

IMPRESSOES = (b"sha256_classificador", b"sha256_extrator")
IGNORADOS = IMPRESSOES + (b"baixado_em",)


def campos_do_cabecalho(linhas):
    """{índice da linha: campo} dos campos ignorados, só dentro do cabeçalho YAML."""
    campos = {}
    for indice, linha in enumerate(linhas[1:], 1):
        if linha.rstrip() == b"---":
            break
        campo = linha.split(b":", 1)[0]
        if campo in IGNORADOS:
            campos[indice] = campo
    return campos


def mascarar(conteudo):
    """Esconde os valores ignorados e mantém as linhas."""
    linhas = conteudo.splitlines(keepends=True)
    for indice, campo in campos_do_cabecalho(linhas).items():
        linhas[indice] = campo + b": *\n"
    return b"".join(linhas)


def sem_impressoes(conteudo):
    """Remove as linhas ignoradas: ganhar ou perder uma delas não é diferença."""
    linhas = conteudo.splitlines(keepends=True)
    ignoradas = campos_do_cabecalho(linhas)
    return b"".join(linha for indice, linha in enumerate(linhas) if indice not in ignoradas)


def linhas_diferentes(publicada, gerada):
    """Diff de duas versões já normalizadas por mascarar ou sem_impressoes."""
    textos = [c.decode("utf-8", "replace").splitlines() for c in (publicada, gerada)]
    diferencas = "\n".join(difflib.unified_diff(*textos, "publicada", "gerada", n=0, lineterm=""))
    return diferencas or "a diferença está só nas quebras de linha"
