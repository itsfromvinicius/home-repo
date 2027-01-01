import tempfile
import unittest
from pathlib import Path

from scripts.fabrica import entrega

HEAD = "4a2529269040801f7e8553902ecb767a3793f2bd"
DA_PR_1467 = r"""## Para decidir

- **Muda:** o relatório de resgate deixa de contar, em "Quem destravou", a parada nunca liberada.
- **Blast Radius:** se falhar, quem lê o relatório vê a contagem de quem destravou errada.
- **Desfazer:** reverter o merge.
- **Provado:** teste falhou antes e passa; um só evento de parada não imprime mais "1 desconhecido". Só com dados sintéticos.
- **Falta provar:** nada
- **Decisão:** só aprovar o merge, sem decisão de produto.
- **Recomendo:** aprovar; correção pequena e só de leitura.
- **Tela:** não muda
- **Door:** two-way
- **Atenção:** ALTA

Decidi manter a parada presa nos motivos e na linha de detalhe (ali ainda aparece "desconhecido") porque o pedido é só sobre a contagem; para desfazer, reverter o merge.

## Summary
Entrega: integral 4a2529269040801f7e8553902ecb767a3793f2bd

Pedido: parada nunca liberada não pode contar em "Quem destravou".

Feito: `resgate.texto` conta ali só as paradas com liberação antes da mescla. `docs/agents/resgate.md` diz isso.

De fora: a coleta, os motivos das paradas e a linha de detalhe de cada parada.

## Evidence

Antes, com um único evento `labeled`:

```text
Quem destravou:
  1 desconhecido
#1 2026-12-27T00:00:00Z: sem registro | desconhecido
```

Depois:

```text
Quem destravou:
#1 2026-12-27T00:00:00Z: sem registro | desconhecido
```

`test_parada_nunca_liberada_nao_conta_em_quem_destravou` falhava com `'  1 desconhecido\n  1 Fábrica' != '  1 Fábrica'` e passa. `test_resgate` e `test_historico_paradas`: 38 testes, OK.

Os freios não reprovaram nada, mas não conferiram nomes de pessoa (a lista não existe nesta máquina).

## Prova real

Head: 4a2529269040801f7e8553902ecb767a3793f2bd

Rodei `resgate.episodios` com um único evento `labeled` e passei o resultado a `resgate.texto`: "Quem destravou:" saiu sem nenhuma contagem, e a parada seguiu em "Motivos das paradas" e no detalhe. O comando contra o GitHub real não rodou (sem `GH_TOKEN` neste trabalho).

## Merge Danger

**Categoria:** conserto

**Muda o produto:** sim

## Mutação medida na implementação

**Mutação:** completa, sem sobreviventes.
Commit medido: 4a2529269040801f7e8553902ecb767a3793f2bd.

Medido pelo implementador na própria máquina da Fábrica: orienta a revisão, não aprova nem trava a PR.

~~~~
Mutação só nas linhas mudadas contra dfa5d43b78
scripts/fabrica/resgate.py, linhas 117-120,123; 1 de 166 mutantes do arquivo; testes (2): scripts/fabrica/test_resgate.py, scripts/fabrica/test_historico_paradas.py
Nota: 1 de 1 mortos (100%), 0 mortos por tempo, 0 aceitos com motivo, 0 inválidos, 9 s
APROVADO
~~~~
"""
SOLTA = next(linha for linha in DA_PR_1467.splitlines() if linha.startswith("Decidi "))


class Vinculo(unittest.TestCase):
    def completar(self, corpo):
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / "corpo.md"
            arquivo.write_text(corpo, encoding="utf-8")
            return entrega.completar(arquivo, HEAD)

    def trocar(self, antes, depois):
        self.assertEqual(1, DA_PR_1467.count(antes), antes)
        return self.completar(DA_PR_1467.replace(antes, depois))

    def test_entrega_integral_fecha_mesmo_com_falha_so_de_formato(self):
        self.assertEqual("Closes", self.completar(DA_PR_1467))
        for antes, depois in (
            (SOLTA, ""),
            (SOLTA, "`comando` solto"),
            (SOLTA, "x" * 900),
            ("o relatório de resgate", "o `relatório` de resgate"),
        ):
            with self.subTest(depois=depois[:30]):
                self.assertEqual("Closes", self.trocar(antes, depois))

    def test_o_que_falta_de_verdade_continua_aberto(self):
        for antes, depois in (
            (f"Entrega: integral {HEAD}", "Entrega: parcial"),
            (f"Entrega: integral {HEAD}", ""),
            ("**Falta provar:** nada", "**Falta provar:** execução real"),
            ("- **Falta provar:** nada\n", ""),
            ("**Desfazer:** reverter o merge.", "**Desfazer:**"),
            ("- **Tela:** não muda\n", ""),
            ("**Door:** two-way", "**Door:** talvez"),
            ("**Atenção:** ALTA", "**Atenção:** pouca"),
            ("**Tela:** não muda", "**Tela:** mostra aviso"),
            ("## Para decidir", "## Resumo"),
            (SOLTA, "Falta provar: a coleta real"),
        ):
            with self.subTest(depois=depois):
                self.assertEqual("Refs", self.trocar(antes, depois))


if __name__ == "__main__":
    unittest.main()
