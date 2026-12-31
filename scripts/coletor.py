"""O contrato dos coletores: ler os argumentos, conferir os links de destino e só então coletar."""
from abc import ABC, abstractmethod
import os
import sys

import copia_original
from repositorios import RAIZ, exigir_links


def registrar_falhas_no_destino(destinos):
    """Falhas de envio vão para o _falhas.jsonl do 1º destino; o coletor que tem o seu o troca depois."""
    pastas = [os.path.join(RAIZ, d) for d in destinos]
    pasta = next((p for p in pastas if os.path.isdir(p)), None)
    if pasta:
        copia_original.registrar_falhas_em(os.path.join(pasta, "_falhas.jsonl"))


def confirmar_perda_dos_campos():
    """Sem as chaves, regravar uma norma apaga os `arquivo_*` dela. Sem resposta, é não."""
    print("Sem o envio ao Internet Archive, regravar as normas apaga os campos arquivo_sha256, "
          "arquivo_bytes e arquivo_copia que elas já tenham. Continuar? [s/N] ", end="", file=sys.stderr, flush=True)
    try:
        return input().strip().lower() in ("s", "sim")
    except EOFError:
        return False


class Coletor(ABC):
    """Cada coletor estende esta classe e roda por `rodar()`."""

    def ler_argumentos(self):
        return sys.argv[1:]

    def regrava_normas(self, argumentos):
        """True quando esta execução reescreve o cabeçalho de normas já gravadas."""
        return False

    @abstractmethod
    def destinos(self, argumentos):
        """Caminhos de repositorios.LIGACOES em que esta execução vai gravar."""

    @abstractmethod
    def coletar(self, argumentos):
        """Baixa e grava. Devolve o código de saída."""

    def rodar(self):
        argumentos = self.ler_argumentos()
        destinos = self.destinos(argumentos)
        exigir_links(*destinos)
        ativo = copia_original.ativar()  # só numa coleta de verdade: importar um coletor não publica nada
        if not ativo and self.regrava_normas(argumentos) and not confirmar_perda_dos_campos():
            print("cancelado: nada foi regravado", file=sys.stderr)
            return 1
        registrar_falhas_no_destino(destinos)
        return self.coletar(argumentos)
