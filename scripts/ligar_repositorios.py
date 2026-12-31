"""Cria, na raiz do repositório do código, os links para os repositórios de legislação vizinhos.

    python3 -I scripts/ligar_repositorios.py

Só liga os clones que existirem. Não altera pasta nem arquivo real: avisa e termina com erro.
"""
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from repositorios import LIGACOES, alvo, destino_do_link, ligado  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent


def ligar(raiz, caminho):
    """"ok", "criado", "sem clone" ou "ocupado"."""
    if ligado(raiz, caminho):
        return "ok"
    link = raiz / caminho
    if link.exists() and not link.is_symlink():
        return "ocupado"
    # um link para outro lugar sai mesmo sem o clone: os scripts gravariam através dele
    if link.is_symlink() and os.readlink(link) != destino_do_link(raiz, caminho):
        link.unlink()
    if not alvo(raiz, caminho).exists():
        return "sem clone"
    link.parent.mkdir(parents=True, exist_ok=True)
    link.unlink(missing_ok=True)
    link.symlink_to(destino_do_link(raiz, caminho))
    return "criado"


def main(raiz=RAIZ):
    # normalizar.py e reconverter.py listam estaduais/ mesmo sem nenhuma UF clonada
    (raiz / "estaduais").mkdir(exist_ok=True)
    estados = {caminho: ligar(raiz, caminho) for caminho in LIGACOES}
    ocupados = [c for c, e in estados.items() if e == "ocupado"]
    sem_clone = [c for c, e in estados.items() if e == "sem clone"]
    criados = sum(e == "criado" for e in estados.values())
    prontos = criados + sum(e == "ok" for e in estados.values())
    print(f"{prontos} de {len(LIGACOES)} links prontos ({criados} criados agora)")
    for caminho in sem_clone:
        print(f"falta o clone {LIGACOES[caminho][0]}: {caminho} não foi ligado")
    for caminho in ocupados:
        print(f"AVISO: {caminho} existe e não é um link; mova o conteúdo e rode de novo",
              file=sys.stderr)
    return 1 if ocupados else 0


if __name__ == "__main__":
    sys.exit(main())
