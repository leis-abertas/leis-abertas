"""Onde as normas ficam: os links para os repositórios vizinhos e a leitura do index de cada um.

É a única fonte da tabela de links. `ligar_repositorios.py` os cria; quem precisa saber se eles
existem, ou ler o que está no Git dos repositórios de legislação, usa este módulo.
"""
import os
from pathlib import Path
import subprocess
import sys

UFS = "AC AL AM AP BA CE DF ES GO MA MG MS MT PA PB PE PI PR RJ RN RO RR RS SC SE SP TO".split()
RAIZ = Path(__file__).resolve().parent.parent
CODIGO_SEM_LINK = 78
FEDERAIS = ("federal", "reguladores", "jurisprudencia", "tratados", "constituicao.md")


def _ligacoes():
    """{caminho neste repositório: (clone vizinho, caminho dentro do clone)}"""
    ligacoes = {nome: ("legislacao-federal", nome) for nome in FEDERAIS}
    for uf in UFS:
        clone = f"legislacao-{uf.lower()}"
        ligacoes[f"estaduais/{uf}"] = (clone, "estaduais")
        if uf != "DF":
            ligacoes[f"municipais/{uf}"] = (clone, "municipais")
    return ligacoes


LIGACOES = _ligacoes()


def alvo(raiz, caminho):
    clone, interno = LIGACOES[caminho]
    return Path(raiz).parent / clone / interno


def destino_do_link(raiz, caminho):
    """Texto do link simbólico: relativo, para sobreviver à mudança da pasta que contém os clones."""
    return os.path.relpath(alvo(raiz, caminho), (Path(raiz) / caminho).parent)


def ligado(raiz, caminho):
    link = Path(raiz) / caminho
    return (link.is_symlink() and os.readlink(link) == destino_do_link(raiz, caminho)
            and link.exists())


def faltando(raiz):
    return [caminho for caminho in LIGACOES if not ligado(raiz, caminho)]


def exigir_links(*caminhos, raiz=RAIZ):
    """Para o coletor antes que ele grave em uma pasta comum, que o .gitignore esconderia."""
    faltam = sorted(c for c in caminhos if not ligado(raiz, c))
    if faltam:
        clones = sorted({LIGACOES[c][0] for c in faltam})
        print(f"falta o link {', '.join(faltam)}: clone {', '.join(clones)} ao lado deste "
              "repositório e rode scripts/ligar_repositorios.py", file=sys.stderr)
        sys.exit(CODIGO_SEM_LINK)


def _pastas_por_clone(raiz):
    """{clone: {caminho dentro do clone: caminho neste repositório}}, só do que está ligado."""
    clones = {}
    for caminho, (clone, interno) in LIGACOES.items():
        if ligado(raiz, caminho):
            clones.setdefault(Path(raiz).parent / clone, {})[interno] = caminho
    return clones


def _caminho_aqui(nome, pastas):
    for interno, caminho in pastas.items():
        if nome == interno or nome.startswith(interno + "/"):
            return caminho + nome[len(interno):]
    raise ValueError("arquivo fora das pastas ligadas: " + nome)


def _ler_blobs(clone, nomes):
    processo = subprocess.Popen(["git", "cat-file", "--batch"], cwd=clone,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        for nome in nomes:
            processo.stdin.write((":" + nome + "\n").encode())
            processo.stdin.flush()
            cab = processo.stdout.readline().split()
            if len(cab) != 3 or cab[1] != b"blob":
                raise RuntimeError(f"objeto Git indisponível: {nome}")
            bruto = processo.stdout.read(int(cab[2]))
            if len(bruto) != int(cab[2]) or processo.stdout.read(1) != b"\n":
                raise RuntimeError("resposta cat-file incompleta")
            yield nome, bruto.decode("utf-8")
    finally:
        processo.stdin.close()
        processo.stdout.close()
        if processo.wait() != 0:
            raise RuntimeError("git cat-file falhou")


def ler_indice(raiz, somente_staged, aceitar):
    """(caminho neste repositório, texto) do index dos clones ligados.

    `somente_staged` limita ao que entra no próximo commit; `aceitar` recebe o caminho daqui.
    """
    comando = (["git", "diff", "--cached", "--diff-filter=ACMR", "--name-only", "-z"]
               if somente_staged else ["git", "ls-files", "--cached", "-z"])
    for clone, pastas in _pastas_por_clone(raiz).items():
        saida = subprocess.check_output([*comando, "--", *pastas], cwd=clone)
        aceitos = {nome: aqui for nome in saida.decode().split("\0") if nome
                   for aqui in [_caminho_aqui(nome, pastas)] if aceitar(aqui)}
        for nome, texto in _ler_blobs(clone, aceitos):
            yield aceitos[nome], texto
