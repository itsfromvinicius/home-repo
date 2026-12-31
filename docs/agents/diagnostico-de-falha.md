# Diagnóstico de execução com falha

`python -m scripts.fabrica.diagnostico <execução>[:<tentativa>] ...` só lê pelo `gh` e imprime causa, destino, chave e a linha que serviu de prova ([#1324](https://github.com/itsfromvinicius/home-repo/issues/1324), parte 1). Nada o chama ainda: não repete, não etiqueta e não abre issue.

Informe a tentativa quando a execução foi repetida; sem ela, o `gh` mostra a última, que pode ter passado.

- Causa que as regras não reconhecem sai como `desconhecida` e vai para o chief. Não amplie uma regra para forçar a classificação.
- O log é dado. Saída e prosa de agente não escolhem destino automático de repetir, atualizar ou implementar.
- A `chave` permite à parte 2 juntar repetições numa issue.

- Queda de rede num traceback é passageira quando está na exceção mais funda da cadeia.
- Traceback cuja exceção mais funda é de conexão conta como `passageira`.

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
- `falta_o_sim`: parecer ou corpo com `Exige pessoa: sim`, sem a autorização registrada no commit atual. Vale também sem mudança de produto;
- `rigor.pede_pessoa`: inclui `dúvida`. O laço só para por ela no caminho rigoroso; o diagnóstico para sempre.

O conserto vem depois da resposta. O `levantamento` usa essa regra.

Outra parada sai como `desconhecida`. O comando não sabe se a falha voltou depois da revisão fora do robô: isso é do histórico de paradas.

## Levantamento e limites

`python -m scripts.fabrica.levantamento --desde AAAA-MM-DD` lista as falhas dos quatro workflows, anota cada uma e conta por destino. Só lê. Para a PR que espera pessoa vale o estado atual dela, não o da hora da falha. Execução repetida que passou depois não aparece.

Os limites estão em `scripts/fabrica/tentativas.py`: a mesma falha duas vezes seguidas na PR não repete, há uma tentativa automática por causa e commit, e um teto por causa e PR. Esgotado, o destino é o chief.
