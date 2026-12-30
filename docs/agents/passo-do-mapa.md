# Passo do mapa (em sombra, nada usa ainda)

`scripts/fabrica/passo_do_mapa.py` diz o próximo passo de cada ticket de um mapa do wayfinder: `esperar`, `pesquisar`, `prototipar`, `executar` ou `dono` (entregar a pergunta). Pesquisa com recibo sai como `encerrar`, sem voto nem PR. Não chama modelo, não lê a rede, não grava e não fica esperando.

- Quem chama entrega o mapa pronto, os tickets, a fronteira já calculada, os recibos e as chaves já vistas.
- A etapa pedida vem em campo próprio. Sem ela, ou contra a etiqueta `wayfinder:*`, não age. `executar` pede autorização registrada.
- O recibo vale para um mapa, um ticket e o conteúdo exato (`versao_de`). Issue fechada não vale: cada bloqueador precisa do seu.
- Limite: se o conteúdo mudar e voltar ao texto antigo, o recibo antigo volta a valer e a chave já vista não repete o passo.

Pedido menor, sem mapa: [entrevista](entrevista.md).

Próximo passo, ainda não ligado:

- GitHub: acordar em issue fechada, reaberta e editada, e na volta de dez minutos (hoje `agent-promote-queued.yml` só promove a fila); montar o `Mapa` e guardar as chaves.
- Lavish: a resposta entra por `crew_decisoes.py` (`recolher_das_paginas`); falta publicar na issue um recibo só com mapa, ticket e versão, sem o texto da resposta.
