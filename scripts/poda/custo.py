from dataclasses import dataclass

from scripts.poda.texto import linhas_de_conteudo


@dataclass(frozen=True)
class Custo:
    removidas: tuple
    bytes_antes: int
    bytes_agora: int


def medir(arvore, frente, lidos):
    guias = [c for c in frente if c.lower().endswith(".md")]
    ficaram = {frase for texto in lidos.values() for _, frase in linhas_de_conteudo(texto)}
    removidas = tuple(
        (arquivo, numero, frase)
        for arquivo in guias
        for numero, frase in linhas_de_conteudo(arvore.texto_antes(arquivo))
        if frase not in ficaram
    )
    return Custo(removidas, sum(map(arvore.bytes_antes, guias)), sum((arvore.raiz / c).stat().st_size for c in lidos))
