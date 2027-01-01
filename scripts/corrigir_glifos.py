#!/usr/bin/env python3
"""Corrige nas normas publicadas as aspas que o mapa de glifos defeituoso trocou (#95).

Compara o texto do PDF original com o da cópia corrigida (mapa_glifos.py) e troca na norma
só os caracteres cujo contexto o PDF confirma. Nada mais muda. Sem --aplicar, só simula.
O PDF municipal é o da edição guardada em municipais/_fonte/_passada; os demais são baixados
da `fonte` para --originais.

    uv run python -I scripts/corrigir_glifos.py --originais /tmp/pdfs ../legislacao-pe [--aplicar]
"""
import argparse
import collections
import functools
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mapa_glifos  # noqa: E402

# os que quase nunca são de verdade, e os que também são aspas legítimas
INEQUIVOCOS, AMBIGUOS = "―‖‗‟", "‘„"
SUSPEITOS = INEQUIVOCOS + AMBIGUOS
# diários municipais (voxtecnologia) e o banco de leis do PA
FONTES_COM_DEFEITO = ("www-storage.voxtecnologia.com.br", "bancodeleis.alepa.pa.gov.br")
TROCAS = frozenset((("―", "“"), ("‖", "”"), ("‗", "‘"), ("‘", "’"),
                    ("„", "‘"), ("‟", "’")))
# espaços e marcação do Markdown, que a norma tem e o PDF não
IGNORADOS = re.compile(r"[\s*#\\_]")
# (caracteres antes, caracteres depois), do contexto mais exigente ao que alcança um título cortado
LARGURAS = ((8, 8), (3, 3), (0, 6), (6, 0))
CAMPO = re.compile(r'^(\w+: ")(.*)("\s*)$')
RAIZ = Path(__file__).resolve().parent.parent


def _chaves(texto, posicao):
    for antes, depois in LARGURAS:
        esquerda = texto[max(0, posicao - antes):posicao]
        direita = texto[posicao + 1:posicao + 1 + depois]
        if len(esquerda) == antes and len(direita) == depois:
            yield (antes, depois, esquerda, texto[posicao], direita)


def indexar(pares):
    """De cada par (texto original, corrigido): contexto -> o que o PDF imprime naquele ponto."""
    indice = collections.defaultdict(set)
    for original, corrigido in pares:
        if len(original) != len(corrigido) or any(
                a != b and (a, b) not in TROCAS for a, b in zip(original, corrigido)):
            raise ValueError("a correção do PDF mudou mais do que os caracteres esperados")
        junto, certo = IGNORADOS.sub("", original), IGNORADOS.sub("", corrigido)
        for posicao, caractere in enumerate(junto):
            if caractere in SUSPEITOS:
                for chave in _chaves(junto, posicao):
                    indice[chave].add(certo[posicao])
    return indice


def _no_pdf(indice, junto, posicao):
    """O caractere que o PDF imprime, ou None se nenhum contexto o decide."""
    for chave in _chaves(junto, posicao):
        if chave in indice:
            return next(iter(indice[chave])) if len(indice[chave]) == 1 else None
    return None


def _corrigir_trecho(trecho, indice):
    posicoes = [i for i, c in enumerate(trecho) if not IGNORADOS.match(c)]
    junto = "".join(trecho[i] for i in posicoes)
    letras, sem_prova = list(trecho), []
    for posicao, original in enumerate(posicoes):
        if trecho[original] not in SUSPEITOS:
            continue
        certo = _no_pdf(indice, junto, posicao)
        if certo is None:
            sem_prova.append(trecho[original])
        else:
            letras[original] = certo
    return "".join(letras), sem_prova


def _trechos(norma):
    """Cada valor do cabeçalho e o H1 à parte, porque terminam onde o texto do PDF continua."""
    if not norma.startswith("---\n"):
        return [("", norma, "")]
    cabecalho, separador, corpo = norma[4:].partition("\n---\n")
    trechos = [("---\n", "", "")]
    for linha in cabecalho.split("\n"):
        campo = CAMPO.match(linha)
        trechos.append((campo[1], campo[2], campo[3] + "\n") if campo else ("", linha, "\n"))
    trechos[-1] = (trechos[-1][0], trechos[-1][1], trechos[-1][2][:-1] + separador)
    h1 = re.match(r"(\n*# )([^\n]*)", corpo)
    if h1:
        trechos.append((h1[1], h1[2], ""))
        corpo = corpo[h1.end():]
    return trechos + [("", corpo, "")]


def corrigir_norma(norma, indice):
    """(norma corrigida, caracteres suspeitos que o PDF não confirmou)."""
    saida, sem_prova = [], []
    for antes, trecho, depois in _trechos(norma):
        corrigido, pendentes = _corrigir_trecho(trecho, indice)
        saida.append(antes + corrigido + depois)
        sem_prova += pendentes
    return "".join(saida), sem_prova


def _pdftotext(pdf, modo):
    return subprocess.run(["pdftotext", "-q", *modo, "-enc", "UTF-8", str(pdf), "-"],
                          capture_output=True, check=True, timeout=900).stdout.decode("utf-8", "replace")


@functools.lru_cache(maxsize=8)
def indice_do_pdf(pdf):
    with mapa_glifos.pdf_corrigido(pdf) as corrigido:
        # duas ordens de leitura: a norma pode ter vindo de colunas ou do fluxo do PDF
        return indexar((_pdftotext(pdf, modo), _pdftotext(corrigido, modo)) for modo in ((), ("-raw",)))


def fonte_de(norma):
    campo = re.search(r'^fonte: "(.*)"\s*$', norma, re.M)
    return json.loads(f'"{campo[1]}"') if campo else None


class Originais:
    """O PDF de cada `fonte`: a edição municipal guardada, ou o documento baixado para `pasta`."""

    def __init__(self, pasta, raiz=RAIZ):
        self.pasta, self.passada = Path(pasta), raiz / "municipais/_fonte/_passada"
        self._rede = None
        self._falhas = {}

    def pdf(self, fonte):
        nome = hashlib.sha256(fonte.encode()).hexdigest() + ".pdf"
        for pasta in (self.passada, self.pasta):
            if (pasta / nome).exists():
                return pasta / nome
        return self._baixar(fonte, self.pasta / nome)

    def _baixar(self, fonte, destino):
        import comum  # só o que falta baixar precisa da rede

        if fonte in self._falhas:
            raise self._falhas[fonte]
        self._rede = self._rede or comum.Rede()
        try:
            status, dados, _ = self._rede.get(fonte)
            if not dados.startswith(b"%PDF"):
                raise ValueError(f"a fonte não devolveu um PDF (HTTP {status})")
        except Exception as erro:
            self._falhas[fonte] = erro
            raise
        self.pasta.mkdir(parents=True, exist_ok=True)
        destino.write_bytes(dados)
        return destino


def pode_ter_o_defeito(norma):
    """O ‘ ou o „ sozinho costuma ser de verdade: só vale nas fontes em que o defeito foi visto."""
    if any(c in norma for c in INEQUIVOCOS):
        return True
    fonte = fonte_de(norma) or ""
    return any(c in norma for c in AMBIGUOS) and any(origem in fonte for origem in FONTES_COM_DEFEITO)


def normas_suspeitas(repositorio):
    saida = subprocess.run(["rg", "--no-ignore", "-l", f"[{SUSPEITOS}]", "-g", "*.md", "-g", "!README.md",
                            str(repositorio)], capture_output=True, text=True)
    if saida.returncode > 1:
        raise RuntimeError(saida.stderr)
    return sorted(p for p in map(Path, saida.stdout.splitlines())
                  if pode_ter_o_defeito(p.read_text(encoding="utf-8")))


def corrigir_arquivo(caminho, originais, aplicar):
    """(mudou, motivo do que ficou sem corrigir ou '')."""
    norma = caminho.read_bytes().decode("utf-8")
    fonte = fonte_de(norma)
    if not fonte:
        return False, "sem fonte"
    try:
        indice = indice_do_pdf(originais.pdf(fonte))
    except Exception as erro:  # uma fonte fora do ar não interrompe o lote
        return False, f"sem original: {erro}"
    corrigida, sem_prova = corrigir_norma(norma, indice)
    if aplicar and corrigida != norma:
        caminho.write_bytes(corrigida.encode("utf-8"))
    return corrigida != norma, f"sem prova no PDF: {''.join(sorted(set(sem_prova)))}" if sem_prova else ""


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("repositorios", nargs="+", type=Path)
    ap.add_argument("--originais", required=True, type=Path)
    ap.add_argument("--relatorio", type=Path, help="JSON com o resultado de cada arquivo")
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args(argv)
    originais, relatorio = Originais(a.originais), {}
    for repositorio in a.repositorios:
        arquivos = normas_suspeitas(repositorio)
        # por fonte, para o índice de cada PDF ser montado uma vez só
        arquivos.sort(key=lambda p: fonte_de(p.read_text(encoding="utf-8")) or "")
        resultados = {str(p): corrigir_arquivo(p, originais, a.aplicar) for p in arquivos}
        relatorio.update(resultados)
        print(f"{repositorio.name}: {len(arquivos)} suspeitos, "
              f"{sum(m for m, _ in resultados.values())} {'corrigidos' if a.aplicar else 'a corrigir'}, "
              f"{sum(bool(motivo) for _, motivo in resultados.values())} com pendência", flush=True)
    if a.relatorio:
        a.relatorio.write_text(json.dumps(relatorio, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
