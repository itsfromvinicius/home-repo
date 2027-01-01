# Quanto custa levar um mapa pequeno do sim até a main?

Ticket: https://github.com/itsfromvinicius/home-repo/issues/1587. Lido em 01/01/2027, até cerca de 11:00 UTC, com a main em `07a74c7b`.

## Resposta curta

- **Tamanho:** 3 ou 4 tarefas por mapa.
- **Tarefa típica na Fábrica:** 1,0 h do pedido à mescla, 2 execuções com agente, 15 minutos de agente.
- **Pior tarefa em cada medida:** 10,4 h, 4 execuções, 56 minutos.
- **Por dia (estimativa):** 2 mapas de 4 tarefas no teto padrão de 20 execuções; cerca de 4 no ritmo de mesclas de 31/12.
- **O que limita primeiro (inferência):** as paradas, se ninguém as atende. Depois, o teto diário, se estiver no padrão.
- **Cota:** sem número. Não dá para dizer se ela acaba antes.

## Método

- `python -m scripts.fabrica medir` e `resgate` não rodaram: leem o GitHub pelo `gh`, que estava sem login. Os números abaixo são uma reconstrução, não a saída desses comandos.
- Fontes: Git local, busca pública do GitHub e páginas públicas de PRs, issues e execuções.
- Amostra: as 44 PRs `agent/issue-*` mescladas de 31/12 a 01/01, da #1275 à #1547, e 259 execuções de implement, review e implement-pr.
- "Execução com agente" é a que teve o job do agente por 1 minuto ou mais. Volta à fila não conta.
- Mediana e p90 pelo posto mais próximo, como em [`medicao.py`](https://github.com/itsfromvinicius/home-repo/blob/07a74c7b/scripts/fabrica/medicao.py).

## Medido: tarefas por mapa

| Spec | Tarefas | Fechadas | Da criação da spec à última tarefa fechada |
|---|---|---|---|
| [#1212](https://github.com/itsfromvinicius/home-repo/issues/1212), Meus Posts | 4 | 4 | 26,9 h |
| [#1207](https://github.com/itsfromvinicius/home-repo/issues/1207), do mapa à entrega | 3 | 2 | 10,7 h, incompleta |
| [#1217](https://github.com/itsfromvinicius/home-repo/issues/1217), resposta no celular | 4 | 2 | 2,4 h, incompleta |
| [#1222](https://github.com/itsfromvinicius/home-repo/issues/1222), CI | 4 | 1 | 1,3 h, incompleta |

- A hora do sim não está registrada: as specs dizem só "confirmado pelo dono em 30/12". Usei a criação da spec.
- Fora da faixa: a [#66](https://github.com/itsfromvinicius/home-repo/issues/66) teve 16 tarefas e não é um mapa pequeno. A [#1266](https://github.com/itsfromvinicius/home-repo/issues/1266) ainda não foi dividida.
- **Essas entregas quase não passaram pela Fábrica.** As PRs das tarefas fechadas saíram de ramos `pi/`. A exceção é a [#1275](https://github.com/itsfromvinicius/home-repo/pull/1275), da tarefa #1216.
- Das 26,9 h da #1212, 9,9 h são o intervalo entre a mescla da [#1257](https://github.com/itsfromvinicius/home-repo/pull/1257) e o primeiro pedido da #1216 na Fábrica.
- A [divisão automática](https://github.com/itsfromvinicius/home-repo/actions/workflows/agent-tickets.yml) tem uma única execução concluída com sucesso, na #1515, que não é spec de mapa.

## Medido: custo por tarefa na Fábrica

| Medida (44 tarefas) | Mediana | p90 | Pior caso |
|---|---|---|---|
| Primeiro pedido até a mescla | 1,0 h | 3,4 h | 10,4 h ([#1366](https://github.com/itsfromvinicius/home-repo/pull/1366)) |
| Primeiro agente até a mescla | 0,7 h | 3,2 h | 9,5 h ([#1331](https://github.com/itsfromvinicius/home-repo/pull/1331)) |
| Execuções com agente | 2 | 3 | 4 ([#1547](https://github.com/itsfromvinicius/home-repo/pull/1547)) |
| Minutos de agente | 15 | 43 | 56 ([#1332](https://github.com/itsfromvinicius/home-repo/pull/1332)) |

O caso comum é uma implementação e uma revisão. São tarefas avulsas, não filhas de spec, exceto a #1216. Execuções anteriores a 31/12 e as de `update-branch` ficaram fora das somas.

### Paradas

- 17 das 44 PRs (39%) tiveram `agent:blocked` ou `needs-a-human`, em 25 episódios.
- Tempo parado por PR que parou: mediana de 25 minutos, pior caso de 464 minutos (7,7 h, #1348).
- 27 das 44 (61%) entraram sem parada e sem commit externo. Até 30/12 eram [6 de 58](https://github.com/itsfromvinicius/home-repo/blob/etapa/1167/ETAPA.md). As regras mudaram no meio, então não é tendência.
- Paradas na issue, antes da PR, não entram aqui.

### Cota

**Sem leitura.** Cada execução grava tokens num artefato de 30 dias ([`agent-implement.yml`](https://github.com/itsfromvinicius/home-repo/blob/07a74c7b/.github/workflows/agent-implement.yml)), e baixá-lo exige login. O custo de tabela só começou a ser gravado com a [#1521](https://github.com/itsfromvinicius/home-repo/pull/1521), mesclada em 01/01 às 08:09 UTC. Não achei registro que ligue execução a porcentagem da janela de 5 h ou de 7 dias. Minutos de agente não substituem cota: implementação e revisão usam modelos diferentes ([mapa](https://github.com/itsfromvinicius/home-repo/blob/07a74c7b/docs/fabrica-mapa.md)).

## Estimado: um mapa de 4 tarefas

Contas sobre os números acima. Somar medianas ou piores casos é aproximação.

| | Típico | Pior caso |
|---|---|---|
| Execuções, com 1 da divisão | 9 | 17 |
| Minutos de agente, sem a divisão | 61 | 224 |
| Horas, uma tarefa após a outra | 4,1 | 41,5 |

- Tarefas sem dependência podem andar juntas e reduzir as horas.
- Chance de ao menos uma parada: cerca de 86%, se as paradas forem independentes (1 − (27/44)⁴).

## Quantos cabem em um dia

| Limite | Mapas de 4 tarefas por dia | Base |
|---|---|---|
| Teto padrão de 20 execuções | 2 (1 no pior caso) | [`porteiro.py`](https://github.com/itsfromvinicius/home-repo/blob/07a74c7b/scripts/fabrica/porteiro.py), `TETO_POR_DIA` |
| Mesclas da Fábrica em 31/12 | 4 | 17 mesclas |
| Execuções com agente em 31/12 | 8 | 80 execuções, também de PRs fora da amostra |
| Cota | sem dado | |

- O teto em uso não é público (`FABRICA_TETO`). Em 01/01 houve 93 execuções com agente até perto das 11:00 UTC, então ele parece estar acima de 20.
- A [fila](https://github.com/itsfromvinicius/home-repo/blob/07a74c7b/scripts/fabrica/fila.py) aceita 5 implementações ao mesmo tempo e 10 lugares no total. Um mapa de 4 cabe; dois já disputam vaga.
- O início automático das tarefas ainda está aberto na [#1242](https://github.com/itsfromvinicius/home-repo/issues/1242). Sem ele, cada tarefa precisa de um pedido separado.
- PR que muda trava, workflow ou instrução dos agentes [espera o sim do dono](https://github.com/itsfromvinicius/home-repo/blob/07a74c7b/docs/fabrica-mapa.md).

**Sugestão para o primeiro teste de um dia fora:** um mapa de até 4 tarefas, sem arquivos protegidos.

## O que falta medir

1. Com login: rodar `medir` e `resgate` no mesmo período e comparar com estas tabelas.
2. Somar os contadores das execuções por tarefa e ler a cota antes e depois de um mapa.
3. Repetir com um mapa que passe inteiro pela Fábrica.

## Termos vagos ou em conflito

- **Mapa, spec, execução, parada, cota e resgate** são usados, mas não têm verbete no `GLOSSARY.md`.
- **Tarefa:** o glossário a separa de ticket, a issue do repo. A divisão da spec chama de tarefa a própria issue filha. Aqui vale esse segundo uso.
- **Mapa pequeno** não tem definição. Usei 3 ou 4 tarefas, o tamanho das quatro specs já divididas.
