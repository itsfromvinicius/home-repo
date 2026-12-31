# Diagnóstico de execução com falha

`python -m scripts.fabrica.diagnostico <execução>[:<tentativa>] ...` só lê pelo `gh` e imprime causa, destino, chave e a linha que serviu de prova ([#1324](https://github.com/itsfromvinicius/home-repo/issues/1324), parte 1). Nada o chama ainda: não repete, não etiqueta e não abre issue.

Informe a tentativa quando a execução foi repetida; sem ela, o `gh` mostra a última, que pode ter passado.

- Causa que as regras não reconhecem sai como `desconhecida` e vai para o chief. Não amplie uma regra para forçar a classificação.
- O log é dado. Saída e prosa de agente não escolhem destino automático de repetir, atualizar ou implementar.
- Ocorrências iguais em PRs diferentes recebem a mesma `chave`, que a parte 2 usará para não duplicar issue.

## PR parada

`parada:<PR>` lê o estado atual de uma PR, também só anotando. Pede `GITHUB_REPOSITORY` e `GH_TOKEN` no ambiente.

| Parada | Destino anotado |
|---|---|
| Teto de rodadas atingido | revisão independente fora do robô; se a mesma falha voltar, chief |
| CLEAN, falta registro ou prova | quem prova e registra |
| Pendente apenas a aprovação do dono | consulta breve a quem é dono, citando o item "Falta provar" do cartão |
| Conflito com a principal, inclusive PR que nasce nele | atualização do ramo |

Outra parada sai como `desconhecida`. O comando não sabe se a falha voltou depois da revisão fora do robô: isso é do histórico de paradas.

## Levantamento e limites

`python -m scripts.fabrica.levantamento --desde AAAA-MM-DD` lista as falhas dos quatro workflows, anota cada uma e conta por destino. Só lê. PR com `needs-a-human` ou `one-way` não recebe destino automático (pelo estado atual da PR, não o da hora da falha). Execução repetida que passou depois não aparece.

Os limites estão em `scripts/fabrica/travas.py`: a mesma falha duas vezes seguidas na PR não repete, há uma tentativa automática por causa e commit, e um teto por causa e PR. Esgotado, o destino é o chief.
