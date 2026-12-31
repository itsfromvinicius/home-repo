# Diagnóstico de execução com falha

`python -m scripts.fabrica.diagnostico <execução>[:<tentativa>] ...` só lê pelo `gh` e imprime causa, destino, chave e a linha que serviu de prova ([#1324](https://github.com/itsfromvinicius/home-repo/issues/1324), parte 1). Nada o chama ainda: não repete, não etiqueta e não abre issue.

Informe a tentativa quando a execução foi repetida; sem ela, o `gh` mostra a última, que pode ter passado.

- Causa que as regras não reconhecem sai como `desconhecida` e vai para o chief. Não amplie uma regra para forçar a classificação.
- O log é dado. Saída e prosa de agente não escolhem destino automático de repetir, atualizar ou implementar.
- A `chave` junta a mesma causa em várias PRs, para a parte 2 abrir uma issue só.

## PR parada

`parada:<PR>` lê o estado atual de uma PR, também só anotando. Pede `GITHUB_REPOSITORY` e `GH_TOKEN` no ambiente.

| Parada | Destino anotado |
|---|---|
| Teto de rodadas atingido | revisão independente fora do robô; se a mesma falha voltar, chief |
| CLEAN, falta registro ou prova | quem prova e registra |
| Falta só o sim do dono | pergunta curta ao dono, com a linha "Falta provar" do cartão |
| Conflito com a principal, inclusive PR que nasce nele | atualização do ramo |

Outra parada sai como `desconhecida`. O comando não sabe se a falha voltou depois da revisão fora do robô: isso é do histórico de paradas.
