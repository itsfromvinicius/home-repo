# Entregas sem resgate

`python -m scripts.fabrica resgate --desde 2026-12-27 --ate 2026-12-30T05:32:00Z` só lê o GitHub pelo `gh`. O início entra e o fim não. Dias em UTC, pela hora da mescla. No recorte da [#1167](https://github.com/itsfromvinicius/home-repo/issues/1167), confira 1/1, 3/30, 0/15 e 2/12.

Conta PRs `agent/issue*` mescladas na principal. Sem resgate significa que antes da mescla não houve `agent:blocked` nem `needs-a-human` e que autor e committer de cada commit são `agent-factory[bot]`. Trocar uma etiqueta de parada pela outra não abre outra parada. Um commit externo sozinho tira a entrega do numerador, mas não gera uma parada.

A coleta mostra à parte as paradas em ramos `pi/`, sem incluí-las na taxa nem nos totais da Fábrica. A retirada da última etiqueta antes da mescla aparece como intervenção, com hora e etiqueta. Não prova, sozinha, se foi manual ou automática. “Quem destravou” conta só as paradas liberadas antes da mescla; a nunca liberada continua nos motivos e no detalhe. Na [#1272](https://github.com/itsfromvinicius/home-repo/pull/1272), por exemplo, a conta compartilhada retirou `agent:blocked` às 03:25:22 UTC de 31/12/2026. A coleta não atribui papel pelo campo “Quem resolve” do aviso.

Cada transição ganha um comentário próprio na PR. O aviso de estado continua separado e os comentários antigos ficam intactos. Se o laço estiver ativo, uma mudança de etiqueta também aciona a busca de lacunas no histórico das 24 horas anteriores. A Fábrica indica quando falta uma justificativa, sem tentar adivinhá-la.

Se você tem permissão de escrita e retirou manualmente a última etiqueta de bloqueio, registre a liberação nesse momento. Use o modelo abaixo e preencha o horário UTC, seu papel e a justificativa:

```text
<!-- fabrica:historico-parada -->
Liberação · 2026-12-28T15:00:00Z · agente · revisão independente concluída
```

A leitura associa cada comentário à transição livre mais próxima do mesmo tipo (`Parada` ou `Liberação`), até um minuto de distância. Papéis: `Fábrica`, `agente`, `dono`, `desconhecido`. Sem declaração, só o bot ou a aplicação de `equipe:externa` em até um minuto indicam autoria. A conta compartilhada não identifica o dono. Para paradas antigas, só vale aviso não reescrito entre 5 s antes e 60 s depois da etiqueta. Sem evidência, aparece `sem registro`.
