# Despachante de etapas (módulo pronto, nada usa ainda)

`scripts/fabrica/despacho.py` entrega uma etapa a um executor e devolve o recibo, sem manter agente aberto. Vale para `research`, `prototype`, `grill-with-docs` e `task`, isolados (`mapa` vazio) ou num mapa. Não chama modelo, não lê a rede e não grava nada.

## Contrato

- `despachar(pedido, executor, versao_atual, guardado)`, com `Guardado(recibos, respostas)`. Quem chama decide versão, permissão (`autorizado`) e liberação (`liberado`); sem os dois, nenhum tipo age.
- `versao_atual()` devolve a versão do conteúdo agora. É lida antes e depois de executar.
- O executor tem `consultar(pedido)`, só para o grill, que devolve os nomes das fontes, e `executar(pedido, fontes)`, que devolve a referência do artefato ou `""`.
- A referência do artefato é opaca (letras, números, `_` e `-`): sem caminho nem conteúdo. O protótipo sem artefato falha.

| Estado | Quando |
|---|---|
| `concluido` | `research` e `task` feitos; `grill-with-docs` e `prototype` com resposta registrada |
| `aguardando` | pergunta feita ou protótipo entregue, sem resposta |
| `falhou` | erro do executor, grill sem fonte, artefato ausente ou inválido |
| `superado` | o conteúdo mudou durante a execução |
| `recusado` | tipo desconhecido, versão antiga, sem permissão ou não liberado |

- Só `libera(recibo, versao)` solta quem depende: `concluido`, mesma versão, mesmo contrato.
- Quem chama guarda os recibos. Com o recibo guardado, o evento repetido volta o mesmo recibo. `falhou` e `superado` só rodam de novo com `tentativa` maior.
- `Resposta(ticket, versao, mapa)` diz que o Dono já respondeu; o texto da resposta não passa por aqui. Protótipo entregue não é voto.

## Limites

- Dois eventos ao mesmo tempo, antes de o primeiro recibo ser guardado, repetem o efeito. Quem ligar precisa serializar por ticket.
- O mesmo vale se o processo morrer entre o efeito e a gravação.

## Ligação (não feita)

- Entrada: um fluxo `workflow_dispatch` com `mapa`, `ticket`, `tipo`, `versao` e `tentativa`. O fluxo confere permissão e liberação por conta própria, nunca pelos campos do disparo, e usa um grupo de concorrência por ticket.
- Volta: um evento de conclusão (`workflow_run` `completed`) lê o recibo, guarda e só então pergunta o que foi liberado. Execução sem recibo conta como falha.
- Etiquetas novas só entram quando houver quem as consuma.
