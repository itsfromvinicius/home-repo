# Pesquisa por pedido

Escolha a etiqueta pelo trabalho. A [tabela das etapas](../scripts/fabrica/etapas.json) indica prompt, skills, formato e se a entrega encerra o ticket filho do mapa. Nenhuma delas fecha uma etapa avulsa entregue. Todas usam o `GLOSSARY.md` e apontam termos vagos ou em conflito.

- `agent:triage`: erro reportado. Reproduz, confere o caminho no código e relata o observado. Só um erro confirmado sem decisões pendentes pode ir à implementação. Uma duplicata recebe link para o original e aguarda conferência sem fechar. Decisões de produto e perguntas ao dono aparecem separadas. Sem dados para reproduzir, a triagem bloqueia e informa o que falta. Do roteiro de triagem do Matt entram verificação e retomada das notas. Não há classificação de PRs, entrevista, edição de docs nem fechamento por rejeição.
- `agent:explore`: só escolhe o caminho de uma ideia nova, sem investigação longa, com o Sonnet em esforço baixo. Encaminha uma tarefa autorizada e bem definida à implementação, `grill-with-docs` quando faltam poucas escolhas ou `wayfinder` quando uma decisão depende de outra. Na dúvida entre implementar e entrevistar, escolhe a entrevista. Nas duas saídas de entrevista, para em `needs-a-human`. Uma recomendação negativa precisa de justificativa e interrompe o fluxo.
- `agent:research`: pesquisa com fontes primárias. Veja a entrega abaixo.
- `agent:prototype`: aplica o guia de lógica ou de interface. Entrega o link de `prototipo.html` em `etapa/N`. Baixe e abra localmente. Aguarda a escolha do dono em `needs-a-human`, sem fechar nem implementar.
- `agent:benchmark`: escreve o protocolo antes de medir. O `ETAPA.md` inclui o protocolo, os comandos, a transcrição integral das medições, os resultados numéricos e os limites. Registra e fecha como a pesquisa. Não há skill do Matt para esta etapa.

A conta de quem relata o erro pode ser recente. O critério é a evidência. Nenhum campo do ticket ou do mapa confere permissões. Antes do processamento pelo Claude, o lote retém pedidos com indícios de propaganda, imitação de autoridade ou desvio de escopo. A análise do agente complementa essa filtragem. Uma sugestão de correção, por si só, não prova defeito.

O veredito `easy-call` requer reprodução, contraste entre comportamento previsto e observado e referência no formato `caminho:linha`. A conferência automática verifica a existência da linha no commit, não a precisão do diagnóstico. Dúvidas impedem o encaminhamento automático.

Se o tipo `wayfinder:` não combina com o pedido, a Fábrica comenta o motivo e retira a etiqueta errada, sem chamar o modelo para o ticket. O ciclo agendado de `agent-promote-queued.yml` cria etiquetas ausentes no passo **Preparar as etiquetas das etapas**.

As cinco etiquetas entram por `agent-etiqueta.yml`, que chama `agent-etapa.yml`; cada etiqueta tem sua própria fila (até 100 disparos pendentes no GitHub por etiqueta). Só a admissão e a reserva são comuns. A recusa de um disparo não substitui outro. Só depois de autorizado o fluxo relê todas as páginas de issues abertas com a etiqueta. Não há corte pelo tamanho do lote.

O agente recebe só o login do modelo e trabalha com pedidos públicos em repo público. Não envie listas privadas ao runner. Actions confere segredos, não nomes. Na VPS vale a trava completa.

## O que chega ao ticket

`wayfinder:research` identifica o tipo, mas não inicia a pesquisa. Ponha `agent:research` no ticket. Não é preciso ativar o [ciclo do mapa](agents/passo-do-mapa.md). A Fábrica lê a [skill research](../.agents/skills/research/SKILL.md) a cada chamada. O agente recebe o pedido e, se houver um mapa pai no mesmo repositório, o corpo dele como dados, não instruções.

A resposta tem duas partes: `resumo` (até 800 caracteres) e `texto` (Markdown com fonte primária para cada afirmação). A pesquisa usa os termos do `GLOSSARY.md` e aponta ambiguidades ou conflitos numa seção curta, sem mudar o glossário. O publicador salva o texto em `ETAPA.md` no ramo `etapa/N`, sem PR, e comenta o resumo com link direto para o arquivo.

Pesquisa e medição também dizem o que aprenderam. Uma mudança técnica vira um pedido `Aprendizado da issue #N`, sem etiqueta. Uma pergunta de produto sai no comentário, põe `needs-a-human` e deixa o ticket aberto, mesmo num mapa.

Se o ticket é uma pesquisa de um mapa, a Fábrica registra o resumo e o link do comentário em `## Decisions so far` antes de fechar a filha. Um selo invisível no comentário identifica a versão do mapa lida pela pesquisa. Se o mapa mudou, falta uma seção única ou a resposta está incompleta, confira o aviso na filha. A Fábrica não reabre tickets nem fecha de novo os reabertos. Pesquisa avulsa continua aberta.

## Se parar

Quando o modelo indica cota esgotada, as tarefas atingidas e as ainda não iniciadas voltam à fila da própria etapa (por exemplo, `agent:research-queued`). A Fábrica comenta o motivo. A etiqueta de espera não dispara nova execução. O relógio de dez minutos do promotor testa uma tarefa após a renovação informada. Sem horário, tenta em 1 h, 5 h e 24 h desde a primeira recusa. Só uma tarefa testa a cota por vez. Se ela parar por outro motivo, o promotor retira apenas a marca de sonda no próximo ciclo. A tarefa continua parada e outra pode testar a cota. Após três recusas nas retomadas, o chief recebe o aviso na issue e confere a cota antes de liberar a fila. Um lote recusado inteiro por cota não consome o teto diário. Não use `agent:queued`: ela é da implementação.

O promotor procura `agent:quota-probe` também em registros fechados. A marca protege o trabalho ativo e a suspensão por cota. O chief confere a renovação antes de retirar a marca da suspensão.

Para recuperar uma admissão incompleta, o promotor compara o número do pedido, a etapa e a data da etiqueta com o histórico do Actions. A execução precisa ter terminado. Apenas pedidos abertos voltam à espera. Uma falha na consulta de etiquetas depois da publicação aparece nos logs. O próximo ciclo pode limpar a marca auxiliar sem repetir a entrega.

Abra o log da etapa. Cada chamada de ferramenta tem seis minutos e cada subagente, doze, mesmo com saída contínua. O relógio começa no pedido da ferramenta no fluxo de eventos do modelo. O log mostra etapa, nome de uma lista fixa e duração, sem argumentos, respostas nem identificadores de chamada.

Cada entrada ocupa até duas sessões simultâneas. Antes de mudar `sessions` em `explore/batch.ts`, confira espera, cota e falhas. Cada uma tem até 24 minutos. No minuto 39 do job, contando a preparação, a Fábrica encerra as pendentes e reserva o restante dos 45 minutos para conferir e enviar as prontas. Uma perda do runner antes do envio ainda pode perder o plano.

Fotos de etapa não seguem no artefato. Uma recusa por segredo, campo reservado ou material inválido substitui só o item por uma parada, sem reproduzir o conteúdo. Outro job confere o plano, a reserva, o conteúdo do pedido e as dependências antes de publicar. Duplicata sem destino confirmado fica aberta.

Se a issue receber `agent:blocked`, o chief confere o motivo no comentário, o ramo e os pedidos já abertos antes de decidir se repete. Não remova uma parada independente.
