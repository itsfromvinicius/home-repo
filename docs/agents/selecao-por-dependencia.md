# Seleção por dependência (em observação, nada usa ainda)

`scripts/fabrica/selecao.py` recebe os pedidos (`fila.Pedido`), o grafo de bloqueios e se ainda cabe uma execução, e devolve as issues liberadas e as retidas com o motivo. Não chama modelo, não envia e não grava.

- O grafo é `{numero: bloqueios}`, com os dicionários de `dependencies/blocked_by`. Issue sem entrada, com `None` ou com bloqueio sem número ou estado fica retida.
- Só libera bloqueador fechado como `completed`. Aberto (mesmo reaberto), `not_planned`, `duplicate` e ciclo retêm. Dependência não é pergunta ao dono.
- Ticket com etiqueta `wayfinder:` só sai se o número estiver em `prontos`: quem chama diz que o mapa está pronto.
- Com `agent:in-progress` não sai de novo, e pedido repetido conta uma vez. O teto é por execução: sem vaga, nada sai.
- Não guarda estado: quem chama recalcula com fatos novos quando um bloqueador fecha e antes de agir.
- Ponto de consumo, preso em `test_selecao.py`: em `entrada.lote`, sobre as issues marcadas e antes de `ler_issue`, que vem antes da reserva e do modelo.
- Antes de ligar: acordar a retida quando o bloqueador fecha, revalidar antes de reservar e de aplicar o plano, lote todo retido sem gastar execução, revisão independente e teste em sombra.

Quem usa esta seleção para pesquisas, também sem consumidor: [descoberta de Research](descoberta-de-research.md).
