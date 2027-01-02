# Pedidos de outro Repo de trabalho

A ronda de dez minutos (`python3 -m scripts.fabrica.ronda`, em `agent-promote-queued.yml`) acha `agent:implement` nas issues dos outros repositórios ligados e responde na própria issue. Por enquanto ela só responde: nada executa o trabalho aceito.

## Incluir um repositório

1. Em `scripts/fabrica/lista.json`, dê à entrada dele `"agente": {"botao": "FABRICA_AGENTE_<NOME>", "vagas": 1}`. `vagas` é quantos pedidos andam ao mesmo tempo nele.
2. Crie no home-repo a variável de Actions com o nome do `botao` e o valor `ligada`. Ausente ou com outro valor, a ronda não lê nem escreve nada lá.
3. O `FACTORY_PAT` precisa alcançar o repositório, com escrita em Issues.

`FABRICA_AGENTES` diferente de `ligada` desliga todos.

## O que a issue recebe

Um comentário só, editado a cada mudança: aceito, na fila, recusado (com o motivo) ou cancelado. A etiqueta `fabrica:pedido` marca as issues que a ronda acompanha.

- Aceito e recusado seguem a regra de quem tem escrita: vale para quem abriu a issue e para quem pôs a etiqueta.
- Issue com `agent:in-progress` já começou: ocupa vaga, e tirar a etiqueta não cancela.
