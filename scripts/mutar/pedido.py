import math
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

CONTAGEM_S = 30


def avisar_na_hora(texto):
    sys.stdout.write(f"{texto}\n")
    sys.stdout.flush()


@dataclass(frozen=True)
class Pedido:
    raiz: Path
    copia: Path
    arquivo: str
    linhas: set
    comando: str
    limite_s: int
    copias: tuple = ()
    fim: float = math.inf
    avisar: Callable = avisar_na_hora
    problemas: list = field(default_factory=list)
    fatia: tuple = (0, 1)
    so: frozenset | None = None
