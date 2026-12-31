"""Audita formato e proveniência dos Markdown; --staged lê exatamente o lote dos
repositórios de legislação ligados.

    python3 -I scripts/auditar.py estaduais/MS
    python3 -I scripts/auditar.py --staged

Não certifica a completude jurídica nem a fidelidade da conversão à fonte.
"""
import argparse
import collections
import contextlib
import datetime as dt
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pastas  # noqa: E402
BASES = ("federal", "estaduais", "reguladores", "jurisprudencia", "tratados", "municipais")
CAMPOS = {"titulo", "tipo", "numero", "data", "versao_texto", "fonte", "baixado_em"}


def erros_de_pasta(caminho, campos):
    """Recusa a norma de uma série dividida que está fora da pasta prevista por `pastas.py`."""
    try:
        esperada = pastas.pasta_esperada(caminho, campos)
    except ValueError as erro:
        return [f"pasta não determinada: {erro}"]
    if esperada is None or esperada == caminho.rpartition("/")[0]:
        return []
    return ["pasta difere da regra da série"]


def validar(texto, caminho, hoje):
    erros, avisos = [], []
    if not texto.startswith("---\n") or "\n---\n" not in texto[4:]:
        return ["cabeçalho ausente ou incompleto"], avisos
    cab, corpo = texto[4:].split("\n---\n", 1)
    campos = {}
    for linha in cab.splitlines():
        m = re.fullmatch(r"([\w]+):[ \t]*(.*)", linha)
        if not m:
            erros.append("linha de cabeçalho inválida")
            continue
        chave, valor = m.groups()
        if chave in campos:
            erros.append(f"campo duplicado: {chave}")
        try:
            campos[chave] = json.loads(valor) if valor.startswith('"') else valor
        except json.JSONDecodeError:
            erros.append(f"string inválida: {chave}")
    erros += [f"campo ausente: {c}" for c in sorted(CAMPOS - campos.keys())]
    for chave in ("titulo", "tipo", "versao_texto", "fonte", "baixado_em"):
        if chave in campos and not campos[chave]:
            erros.append(f"campo vazio: {chave}")
    for chave in ("data", "data_publicacao", "baixado_em"):
        if chave not in campos:
            continue
        valor = campos[chave]
        if not valor:
            avisos.append(f"{chave} não informada")
            continue
        try:
            data = dt.date.fromisoformat(valor)
            if data > hoje:
                erros.append(f"{chave} futura: {valor}")
        except (TypeError, ValueError):
            erros.append(f"{chave} inválida: {valor}")
    fonte = urlparse(str(campos.get("fonte", "")))
    if fonte.scheme not in ("http", "https") or not fonte.hostname:
        erros.append("fonte não é URL HTTP(S)")
    if caminho.startswith("estaduais/") and campos.get("uf") != caminho.split("/")[1]:
        erros.append("UF do cabeçalho difere da pasta")
    erros += erros_de_pasta(caminho, campos)
    linhas = corpo.lstrip().splitlines()
    if not linhas or not linhas[0].startswith("# "):
        erros.append("título H1 ausente")
    elif not "\n".join(linhas[1:]).strip():
        erros.append("corpo vazio")
    if "\x00" in texto:
        erros.append("caractere NUL")
    return erros, avisos


def eh_norma(nome):
    """Caminho, relativo à raiz, de um documento do acervo."""
    p = Path(nome)
    return (p.suffix == ".md" and p.name != "README.md" and p.parts[0] in BASES
            and not any(c.startswith(("_", ".")) for c in p.parts))


def documentos(alvos, staged):
    if staged:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from repositorios import ler_indice
        yield from ler_indice(RAIZ, True, eh_norma)
    else:
        import os
        for alvo in alvos or BASES:
            for raiz, dirs, arquivos in os.walk(RAIZ / alvo, followlinks=True):
                dirs[:] = [d for d in dirs if not d.startswith(("_", "."))]
                for nome in arquivos:
                    if nome.endswith(".md") and nome != "README.md":
                        path = Path(raiz) / nome
                        yield str(path.relative_to(RAIZ)), path.read_text(encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("alvos", nargs="*")
    ap.add_argument("--staged", action="store_true")
    ap.add_argument("--falhas", help="grava todos os caminhos com erro em JSONL")
    a = ap.parse_args()
    if a.staged and a.alvos:
        ap.error("use --staged ou caminhos, sem combinar os dois")
    hoje = dt.datetime.now(ZoneInfo("America/Recife")).date()
    cont, avisos, motivos, exemplos = collections.Counter(), collections.Counter(), collections.Counter(), []
    destino = open(a.falhas, "w", encoding="utf-8") if a.falhas else contextlib.nullcontext()
    with destino as registro:
        for nome, texto in documentos(a.alvos, a.staged):
            erros, alertas = validar(texto, nome, hoje)
            cont["arquivos"] += 1
            cont["com_erros"] += bool(erros)
            avisos.update(alertas)
            motivos.update(erros)
            if erros:
                caso = {"arquivo": nome, "erros": erros}
                if len(exemplos) < 25:
                    exemplos.append(caso)
                if registro:
                    registro.write(json.dumps(caso, ensure_ascii=False) + "\n")
                    registro.flush()
    print(json.dumps({"origem": "index Git" if a.staged else "disco", "contagens": cont,
                      "avisos": avisos, "erros": motivos, "exemplos": exemplos}, ensure_ascii=False))
    return 1 if cont["com_erros"] or not cont["arquivos"] else 0


if __name__ == "__main__":
    sys.exit(main())
