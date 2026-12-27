from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Pedido:
    raiz: Path
    copia: Path
    arquivo: str
    linhas: set
    comando: str
    limite_s: int
