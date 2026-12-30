# Pesquisa por pedido

Aplique `agent:explore` na issue. Cada disparo espera sua vez (até 100 pendentes no GitHub). A recusa de um disparo não substitui outro. Só depois de autorizado o fluxo relê todas as páginas de issues abertas com a etiqueta. Não há corte pelo tamanho do lote.

O agente recebe só o login do modelo e trabalha com pedidos públicos em repo público. Não envie listas privadas ao runner. Actions confere segredos, não nomes. Na VPS vale a trava completa.

## Se parar

Abra o log de Explore. Cada chamada de ferramenta tem seis minutos e cada subagente, doze, mesmo com saída contínua. O relógio começa no pedido da ferramenta no fluxo de eventos do modelo. O log mostra etapa, nome de uma lista fixa e duração, sem argumentos, respostas nem identificadores de chamada.

Até três pesquisas rodam juntas. Cada uma tem até 24 minutos. No minuto 39 do job, contando a preparação, a Fábrica encerra as pendentes e reserva o restante dos 45 minutos para conferir e enviar as prontas. Uma perda do runner antes do envio ainda pode perder o plano.

Cada [etapa](fabrica.md#etapa-pedida) entrega pergunta, método, comandos, saída bruta, resultado e limites. Fotos de etapa não seguem no artefato. Uma recusa por segredo, campo reservado ou material inválido substitui só o item por uma parada, sem reproduzir o conteúdo. Outro job confere o plano e publica. Duplicata sem destino confirmado fica aberta.

Se a issue receber `agent:blocked`, o chief confere o motivo no comentário, o ramo e os pedidos já abertos antes de decidir se repete. Não remova uma parada independente.
