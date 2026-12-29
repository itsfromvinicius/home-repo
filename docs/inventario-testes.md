# Inventário de testes em sombra

Procura testes com custo que talvez não acrescentem cobertura. Só lê, não apaga, não cria exceção e não é check: nenhuma PR depende dele (#979).

```
python3 -m scripts.inventario_testes                 # amostra: scripts/video e test_chegada
python3 -m scripts.inventario_testes scripts/fabrica # outra pasta
python3 -m scripts.inventario_testes --defeitos      # planta os defeitos conhecidos
```

`--json` dá o mesmo conteúdo em JSON.

## Como ler

Toda linha é uma **candidata**, nunca um defeito.

| Sinal | O que foi visto | Quando é legítimo |
|---|---|---|
| `assert-constante` | só constantes na asserção | marcador de "chegou aqui" |
| `mesma-expressao` | os dois lados iguais | determinismo (`test_selo`), idempotência (`test_chegada`) |
| `mesma-funcao` | igualdade entre duas chamadas da mesma função | comparar entradas que devem dar o mesmo resultado |
| `corpo-repetido` | mesmo corpo, mesmo `setUp`, imports, decoradores e auxiliares do arquivo | nomes que documentam regras diferentes |
| `pulado` | o teste pode não rodar, conforme a máquina | dependência que o CI tem |

`mesma-funcao` ignora certos nomes genéricos, como `dumps`, `get` e `join` (a lista é `GENERICAS`, em `scripts/inventario_testes/sinais.py`), salvo quando o arquivo de teste importa a função, ou o módulo ou a classe dela, de fora da biblioteca padrão: `codec.dumps` do projeto entra, `json.dumps` não. Nome genérico definido no próprio teste ou chamado numa variável, como `cliente.get`, continua de fora: ali a ausência de candidata não diz nada.

O custo é o do módulo inteiro, de `scripts/freios/tempos.json`. «sem dado» não é zero: o arquivo só guarda módulos de 0,5 s ou mais. O relatório diz também quanto o próprio inventário levou.

## Cobertura marginal

`--defeitos` copia o repo para uma pasta temporária, roda os módulos de cada defeito sem e com ele e diz se só o controle pega, se outros também pegam ou se ninguém pega. A lista está em `scripts/inventario_testes/defeitos.json`; trecho que mudou aparece como «sem medida».

"Outros também pegam" vale só para aquele defeito e aqueles módulos. Não prova que o teste sobra. Antes de propor remover um teste, meça também as linhas que ele cobre com `scripts.mutar` (skill mutation-testing) e leve a proposta ao Dono.

O `HOME` dos testes plantados é temporário, mas não há outro isolamento: plante defeito só em teste que já roda no CI.

## Quando reavaliar

Nada está agendado. Rode à mão, nos alvos escolhidos:

- **Mudança relevante:** quando `git diff --name-only <commit da última leitura>..origin/main -- scripts/video scripts/posts_x/test_chegada.py` listar algo. Os guias afetados pelo diff (#970, `scripts/guias`) podem apontar os alvos quando entrarem na `main`.
- **Cadência:** junto da leitura da retro diária (#966, `scripts/fabrica/retro.py`), quando ela entrar na `main`.

Ao reler, compare com o `--json` guardado da vez anterior e olhe só as candidatas novas. Ligar um dos dois ao inventário é outra Tarefa.
