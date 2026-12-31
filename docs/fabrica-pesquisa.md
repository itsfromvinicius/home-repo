# Pesquisa por pedido

Para buscar fontes, comparar documentos ou apurar um fato, use `agent:research`. Research só entrega pesquisa, nunca implementação, protótipo ou fechamento de duplicata. Para triagem, use `agent:explore`. Com `wayfinder:research` a triagem transfere para Research sem chamar o modelo. Protótipo, benchmark e entrevista continuam pelo Explore até terem fluxo próprio.

O agente lê `.agents/skills/research/SKILL.md` na hora e usa os termos do `GLOSSARY.md`. A resposta curta vai no ticket, com o link do texto completo em `etapa/N`. Em um ticket `wayfinder:research` filho de um mapa, a Fábrica acrescenta uma linha em `Decisions so far` e fecha o ticket. Pergunta de produto segue escrita nessa linha. Sem mapa pai com essa seção, o ticket fica aberto e o log avisa.

`agent:research` em ticket de outro tipo (`wayfinder:prototype`, `grilling`, `task` ou `map`) é recusada antes de chamar o modelo: a issue recebe `agent:blocked` e um comentário com o motivo. Tire `agent:blocked` e use `agent:explore`.

Com a Fábrica ligada, o primeiro ciclo agendado de `agent-promote-queued.yml` prepara a etiqueta `agent:research` antes de procurar pedidos. Não é preciso iniciar Explore. Se a etiqueta faltar, confira o passo **Preparar a etiqueta de pesquisa**.

Cada entrada chama `agent-etapa.yml` e tem sua própria fila (até 100 disparos pendentes no GitHub por entrada). Só a admissão e a reserva são comuns. A recusa de um disparo não substitui outro. Só depois de autorizado o fluxo relê todas as páginas de issues abertas com a etiqueta. Não há corte pelo tamanho do lote.

O agente recebe só o login do modelo e trabalha com pedidos públicos em repo público. Não envie listas privadas ao runner. Actions confere segredos, não nomes. Na VPS vale a trava completa.

## Se parar

Quando o modelo indica cota esgotada, as tarefas atingidas e as ainda não iniciadas voltam à fila da própria etapa (`agent:explore-queued` ou `agent:research-queued`). A Fábrica comenta o motivo. A etiqueta de espera não dispara nova execução. O relógio de dez minutos do promotor testa uma tarefa após a renovação informada. Sem horário, tenta em 1 h, 5 h e 24 h desde a primeira recusa. Só uma tarefa testa a cota por vez. Se ela parar por outro motivo, o promotor retira apenas a marca de sonda no próximo ciclo. A tarefa continua parada e outra pode testar a cota. Após três recusas nas retomadas, o chief recebe o aviso na issue e confere a cota antes de liberar a fila. Um lote recusado inteiro por cota não consome o teto diário. Não use `agent:queued`: ela é da implementação.

O promotor procura `agent:quota-probe` também em registros fechados. A marca protege o trabalho ativo e a suspensão por cota. O chief confere a renovação antes de retirar a marca da suspensão.

Para recuperar uma admissão incompleta, o promotor compara o número do pedido, a etapa e a data da etiqueta com o histórico do Actions. A execução precisa ter terminado. Apenas pedidos abertos voltam à espera. Uma falha na consulta de etiquetas depois da publicação aparece nos logs. O próximo ciclo pode limpar a marca auxiliar sem repetir a entrega.

Abra o log da etapa. Cada chamada de ferramenta tem seis minutos e cada subagente, doze, mesmo com saída contínua. O relógio começa no pedido da ferramenta no fluxo de eventos do modelo. O log mostra etapa, nome de uma lista fixa e duração, sem argumentos, respostas nem identificadores de chamada.

Cada entrada ocupa até duas sessões simultâneas, quatro no total. Antes de mudar `sessions` em `explore/batch.ts`, confira espera, cota e falhas. Cada uma tem até 24 minutos. No minuto 39 do job, contando a preparação, a Fábrica encerra as pendentes e reserva o restante dos 45 minutos para conferir e enviar as prontas. Uma perda do runner antes do envio ainda pode perder o plano.

Cada [etapa](fabrica.md#etapa-pedida) entrega pergunta, método, comandos, saída bruta, resultado e limites. Fotos de etapa não seguem no artefato. Uma recusa por segredo, campo reservado ou material inválido substitui só o item por uma parada, sem reproduzir o conteúdo. Outro job confere o plano, a reserva, o conteúdo do pedido e as dependências antes de publicar. Duplicata sem destino confirmado fica aberta.

Se a issue receber `agent:blocked`, o chief confere o motivo no comentário, o ramo e os pedidos já abertos antes de decidir se repete. Não remova uma parada independente.
