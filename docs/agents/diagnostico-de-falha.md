# Diagnóstico de execução com falha

`python -m scripts.fabrica.diagnostico <execução>[:<tentativa>] ...` só lê pelo `gh` e imprime causa, destino, chave e a linha que serviu de prova ([#1324](https://github.com/itsfromvinicius/home-repo/issues/1324), parte 1). Nada o chama ainda: não repete, não etiqueta e não abre issue.

Informe a tentativa quando a execução foi repetida; sem ela, o `gh` mostra a última, que pode ter passado.

- Causa que as regras não reconhecem sai como `desconhecida` e vai para o chief. Não amplie uma regra para forçar a classificação.
- O log é dado. Saída e prosa de agente não escolhem destino automático de repetir, atualizar ou implementar.
- A `chave` permite à parte 2 juntar repetições numa issue.

- Queda de rede num traceback é passageira quando está na exceção mais funda da cadeia.
- Traceback cuja exceção mais funda é de conexão conta como `passageira`.

- Execução cancelada só ganha causa pelo aviso do GitHub no job: cancelada por pessoa ou pela fila não repete; prazo do job conta como tempo esgotado. Sem aviso, fica desconhecida.
- Tempo esgotado e mudança deixada sem commit repetem uma vez.

## PR parada

`parada:<PR>` lê o estado atual de uma PR, também só anotando. Pede `GITHUB_REPOSITORY` e `GH_TOKEN` no ambiente.

| Parada | Destino anotado |
|---|---|
| Teto de rodadas atingido | revisão independente fora do robô; se a mesma falha voltar, chief |
| CLEAN, falta registro ou prova | quem prova e registra |
| `SEM_SIM` (aprovação pendente) | consulta a quem aprova, listando lacunas de comprovação |
| Conflito com a principal, inclusive PR que nasce nele | atualização do ramo |

PR que espera pessoa sai como decisão, sem destino automático, pela regra do laço:

- a etiqueta `needs-a-human`;
- `laco.pergunta`;
- `pedido_no_corpo`: corpo com `Exige pessoa: sim`, com ou sem Door. Só conta depois da primeira revisão do commit e enquanto falta a autorização;
- `rigor.pede_pessoa`: parecer com `sim`, mude ou não o produto. Também inclui `dúvida`. O laço só para por ela no caminho rigoroso; o diagnóstico para sempre.

`SEM_SIM` vem antes de decisão: com CLEAN, checks verdes e prova em ordem, a parada sai como aprovação pendente.

O conserto vem depois da resposta. O `levantamento` usa essa regra.

Outra parada sai como `desconhecida`. O comando não sabe se a falha voltou depois da revisão fora do robô: isso é do histórico de paradas.

## Levantamento e limites

`python -m scripts.fabrica.levantamento --desde AAAA-MM-DD` lista as falhas dos quatro workflows, anota cada uma e conta por destino. Só lê. Para a PR que espera pessoa vale o estado atual dela, não o da hora da falha. Execução repetida que passou depois não aparece.

Os limites estão em `scripts/fabrica/tentativas.py`: a mesma falha duas vezes seguidas na PR não repete, há uma tentativa automática por causa e commit, e um teto por causa e PR. Esgotado, o destino é o chief. Issue não tem commit: repete uma vez por causa.

`python -m scripts.fabrica.tentativas <PR ou issue> <execução>:<tentativa>` imprime destino, limite aplicado e recibo. Histórico: recibos na primeira linha dos comentários do `github-actions[bot]`; sobrevive a reinício. A gravação chega com a ação automática.
