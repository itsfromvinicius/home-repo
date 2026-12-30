# Do mapa à spec

Ponha `agent:spec` em uma issue aberta com `wayfinder:map`, sem etapa em andamento nem parada, depois de fechar as filhas. Quem escreveu o mapa e quem pede precisam de escrita. Com a Fábrica desligada, o fluxo ainda explica a recusa e retira o pedido. Não chama o modelo. A mesma regra vale para o teto diário e as pendências.

O fluxo [agent-spec](../../.github/workflows/agent-spec.yml) serializa pedidos por mapa. Antes de verificar se há filhas abertas, procura a marca da spec entre issues abertas e fechadas. Se já existe, responde com o link em vez de iniciar outra redação. Não edite a marca no fim da spec.

A reserva antecede a leitura pela skill `to-spec`. O redator não tem escrita no GitHub. Antes de abrir a issue, o publicador compara as duas leituras do material, verifica a reserva e as permissões e procura cada citação no comentário de origem. Uma citação exata ainda pode estar fora de contexto.

O código conserva decisões do mapa ligadas ao mapa ou às filhas. Um link para comentário precisa coincidir com a origem coletada naquela issue. Sem origem, pede esclarecimento. Limites de escopo não precisam de link. A spec é outra issue, sem disparar implementação. Uma citação divergente vira pergunta, com link apenas para fontes conhecidas. Sem nenhuma citação confirmada, com formato inválido ou com possível segredo, não há publicação.

O mapa distingue falta de cota, prazo esgotado, formato inválido e outras falhas. Não recebe a saída bruta do redator. Se a cota acabar, reponha `agent:spec` após o reset. A retomada ainda é manual. Para integrar com a [#1199](https://github.com/itsfromvinicius/home-repo/pull/1199), o publicador deverá registrar a espera de `agent:spec` em `cota_etapa` e o promotor deverá reconhecer essa etapa antes de recolocar a etiqueta.
