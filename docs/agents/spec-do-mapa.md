# Do mapa à spec

Ponha `agent:spec` em uma issue aberta com `wayfinder:map`, sem etapa em andamento nem parada, depois de fechar as filhas. Quem escreveu o mapa e quem pede precisam de escrita. Com a Fábrica desligada, o fluxo ainda explica a recusa e retira o pedido. Não chama o modelo. A mesma regra vale para o teto diário e as pendências.

O fluxo [agent-spec](../../.github/workflows/agent-spec.yml) serializa pedidos por mapa. Procura a marca da spec entre issues abertas e fechadas. Se já existe, responde com o link em vez de iniciar outra redação. Não edite a marca no fim da spec.

A reserva antecede a leitura pela skill `to-spec`. O redator não tem escrita no GitHub. Antes de abrir a issue, o publicador compara as duas leituras do material, verifica a reserva e as permissões e procura cada citação no comentário de origem. Uma citação exata ainda pode estar fora de contexto.

O código conserva decisões do mapa ligadas ao mapa ou às filhas. Sem origem, pede esclarecimento. Limites de escopo não precisam de link. A spec é outra issue, sem disparar implementação. Se a redação falhar, confira o motivo no mapa antes de pedir de novo.
