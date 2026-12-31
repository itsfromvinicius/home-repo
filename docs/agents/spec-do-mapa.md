# Do mapa à spec

Ponha `agent:spec` em uma issue aberta com `wayfinder:map`, sem etapa em andamento nem parada, depois de fechar as filhas. Quem escreveu o mapa e quem pede precisam de escrita. Com a Fábrica desligada, o fluxo ainda explica a recusa e retira o pedido. Não chama o modelo. A mesma regra vale para o teto diário e as pendências.

O fluxo [agent-spec](../../.github/workflows/agent-spec.yml) serializa pedidos por mapa. Antes de verificar se há filhas abertas, confere o total de filhas e procura a marca da spec tanto nas filhas quanto nas issues abertas e fechadas. Se já existe, responde com o link em vez de iniciar outra redação. Não edite a marca no fim da spec.

Antes de criar a spec, o publicador deixa no mapa um comentário de reserva (`criacao-da-spec-do-mapa`). Se o link não aparecer, confira a execução, as filhas e as issues abertas e fechadas. Uma busca vazia não comprova que a criação falhou. Só se confirmar que a issue não foi criada, apague esse comentário e reaplique a etiqueta.

A reserva da execução antecede a redação. O pedido começa com a [skill `to-spec`](../../.agents/skills/to-spec/SKILL.md) inteira, lida a cada execução. O complemento adapta o processo sem conversa: em português, sem publicar nem aplicar `ready-for-agent`. Antes de perguntar, o redator consulta o código e as filhas; as lacunas antigas do mapa não são copiadas automaticamente. O redator não tem escrita no GitHub. Antes de abrir a issue, o publicador compara as duas leituras do material, verifica a reserva e as permissões e procura cada citação no comentário de origem ou no corpo do mapa. Uma citação exata ainda pode estar fora de contexto.

O corpo segue as sete seções da skill. As costuras fazem parte das decisões de teste. Uma decisão traz a síntese e um link curto; o trecho literal serve só à conferência. Uma escolha técnica sugerida termina em `(proposta)`. Propostas não contam como fontes. Questões de produto, dinheiro, privacidade ou permissão vão para o dono. As técnicas e as pendências de conferência de fontes vão para o Chief. A confirmação do dono é uma etapa separada.

Se houver perguntas, um único comentário na spec separa os dois destinatários. A marca nas notas vincula o conteúdo esperado. Se o envio falhar, a execução aponta a spec criada. Confira se o comentário chegou antes de intervir. Reaplicar `agent:spec` só devolve o link: não recria a spec nem tenta comentar de novo. Sem o comentário íntegro a divisão para.

Cada linha do mapa com origem válida entra inteira nas decisões de implementação, antes das sínteses do redator. Um link para comentário precisa coincidir com a origem coletada naquela issue. Sem origem, pede esclarecimento. Limites de escopo não precisam de link. A spec é outra issue, sem disparar implementação. Uma citação divergente vira pergunta, com link apenas para fontes conhecidas. Sem nenhuma citação confirmada, com formato inválido ou com possível segredo, não há publicação.

O mapa distingue falta de cota, prazo esgotado, formato inválido e outras falhas. Não recebe a saída bruta do redator. Se a cota acabar, reponha `agent:spec` após o reset. A retomada ainda é manual. Para integrar com a [#1199](https://github.com/itsfromvinicius/home-repo/pull/1199), o publicador deverá registrar a espera de `agent:spec` em `cota_etapa` e o promotor deverá reconhecer essa etapa antes de recolocar a etiqueta.
