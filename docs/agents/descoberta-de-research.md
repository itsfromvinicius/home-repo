# Descoberta de Research (em observação, nada usa ainda)

`scripts/fabrica/descoberta.py` recebe um retrato de um mapa e diz que pesquisas podem começar sem voto do dono. Não chama modelo, não envia e não grava. `descobrir(retrato, consumidor)` devolve `elegiveis`, `sem_consumidor`, `retidas` (com o motivo) e `motivo` (quando o mapa inteiro não pode ser avaliado).

Só entra filha aberta com `wayfinder:research`; `agent:implement` não é sinônimo. Ficam retidas as que já têm pedido da Fábrica e as com `needs-info`, `needs-triage`, `ready-for-human` ou `wontfix`. Os bloqueios seguem a [seleção por dependência](selecao-por-dependencia.md), e a autorização do mapa segue o [passo do mapa](passo-do-mapa.md).

## O que quem chama precisa entregar

- `filhas` e cada entrada de `bloqueios` são `Leitura(itens, completa)`. `completa` só é verdadeiro quando a paginação foi até o fim; sem ele a leitura conta como cortada. Os totais do GitHub (`sub_issues_summary`, `issue_dependencies_summary`) também precisam bater.
- Cada filha relida em `issues/N`, como no passo do mapa: sem `parent_issue_url` ela fica retida.
- `pedidas`: números já pedidos ou entregues antes, pelo ramo `etapa/N`, pelo comentário de resposta ou pelo histórico de etiquetas. Com `None`, nada sai. Pedida sem recibo só sai por nova tentativa explícita. Com recibo, vale a versão: editar a issue a libera de novo, o que o passo do mapa não faz.
- `evidencias[numero]`: revisão da evidência relevante. A versão é o resumo de título, corpo e essa revisão.
- `recibos`: conjunto de `Sugestao(numero, versao, tentativa)` já pesquisadas.
- `tentativas[numero] = (versao, n)`: nova tentativa explícita. Issue reaberta sem mudança conhecida, ou pedida sem recibo, só sai assim, com `n` de 2 em diante.

## Limites

- A reserva é lida (etiqueta ou responsável), não criada: dois leitores do mesmo retrato sugerem a mesma issue. Quem consumir precisa reservar antes de agir.
- Nada lê o GitHub, guarda recibo ou chama o módulo. O passo do mapa continua como estava.
