# Entrevista do pedido menor (módulo pronto, nada usa ainda)

`scripts/fabrica/entrevista.py` encerra a entrevista de um pedido sem mapa: `registrar(cliente, numero, recibo, resposta)` comenta no próprio pedido a intenção, o limite e a prova esperada. Não cria spec nem tarefa, não troca etiqueta e não inicia execução.

- O `recibo` é o objeto que o despachante da #969 devolve (contrato 2, `grill-with-docs`, `mapa` vazio). A `resposta` é uma `Decisao` já resumida para publicar: o comentário é público.
- Quem chama usa `versao(pedido)` como versão, no recibo e na resposta.

| Saída | Quando |
|---|---|
| `aguardando` | o recibo espera resposta, ou falta intenção, limite ou prova; nada é gravado |
| `recusada` | recibo de outra etapa, pedido ou contrato, ou título e corpo que mudaram; nada é gravado |
| `registrada` | a decisão desta versão está no pedido, comentada agora ou antes |

Texto que parece segredo ou usa campo reservado levanta `Recusa`, antes de qualquer leitura ou gravação.

## Limites de quem ligar

- Serialize por pedido: dois eventos ao mesmo tempo podem comentar duas vezes.
- Comente como `github-actions[bot]`. A marca de outro autor não vale, então outra conta repetiria o comentário.
- Uma segunda resposta para a mesma versão não substitui a primeira.
