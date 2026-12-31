"""O contrato dos coletores: ler os argumentos, conferir os links de destino e só então coletar."""
from abc import ABC, abstractmethod
import sys

from repositorios import exigir_links


class Coletor(ABC):
    """Cada coletor estende esta classe e roda por `rodar()`."""

    def ler_argumentos(self):
        return sys.argv[1:]

    @abstractmethod
    def destinos(self, argumentos):
        """Caminhos de repositorios.LIGACOES em que esta execução vai gravar."""

    @abstractmethod
    def coletar(self, argumentos):
        """Baixa e grava. Devolve o código de saída."""

    def rodar(self):
        argumentos = self.ler_argumentos()
        exigir_links(*self.destinos(argumentos))
        return self.coletar(argumentos)
