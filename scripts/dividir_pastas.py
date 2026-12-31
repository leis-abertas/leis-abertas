"""Move as normas das séries divididas para as pastas que `pastas.py` define. Só muda o lugar.

    python3 -I scripts/dividir_pastas.py            # simulação
    python3 -I scripts/dividir_pastas.py --aplicar

Para antes de mover qualquer arquivo se algum destino já existir. Pode ser rodado de novo.
"""
import collections
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pastas  # noqa: E402
from repositorios import exigir_links  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent


def campos(md):
    texto = md.read_text(encoding="utf-8")
    cabecalho = texto.split("\n---\n", 1)[0]
    return {chave: valor.strip().strip('"')
            for chave, valor in re.findall(r"^(\w+):(.*)$", cabecalho, re.M)}


def destino(caminho, campos_da_norma):
    """Onde o `.md` deve ficar; o próprio caminho quando já está certo ou não é dividido."""
    esperada = pastas.pasta_esperada(caminho, campos_da_norma)
    return caminho if esperada is None else f"{esperada}/{caminho.rpartition('/')[2]}"


def planejar(raiz):
    """[(origem, destino)] do que está fora do lugar."""
    movimentos = []
    for serie in pastas.SERIES:
        for md in sorted((raiz / serie).rglob("*.md")):
            caminho = md.relative_to(raiz).as_posix()
            if md.name == "README.md" or pastas.serie_de(caminho) is None:
                continue
            novo = destino(caminho, campos(md))
            if novo != caminho:
                movimentos.append((caminho, novo))
    return movimentos


def colisoes(raiz, movimentos):
    vezes = collections.Counter(novo for _, novo in movimentos)
    return sorted(novo for novo, n in vezes.items() if n > 1 or os.path.lexists(raiz / novo))


def mover(raiz, movimentos):
    for origem, novo in movimentos:
        (raiz / novo).parent.mkdir(parents=True, exist_ok=True)
        (raiz / origem).rename(raiz / novo)


def main(aplicar, raiz=RAIZ):
    movimentos = planejar(raiz)
    ocupados = colisoes(raiz, movimentos)
    if ocupados:
        print("destino já existe, nada foi movido:", *ocupados[:20], sep="\n  ", file=sys.stderr)
        return 1
    if aplicar:
        mover(raiz, movimentos)
    print(f"{len(movimentos)} arquivos " + ("movidos" if aplicar else "a mover (use --aplicar)"))
    return 0


if __name__ == "__main__":
    exigir_links("reguladores", "jurisprudencia", "estaduais/SC")
    sys.exit(main("--aplicar" in sys.argv))
