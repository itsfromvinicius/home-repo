# Retro diária sem modelo

`python -m scripts.fabrica retro --entrada dia.json --desde 2026-12-28 --ate 2026-12-29` (UTC; `--desde` entra, `--ate` fica de fora). Só lê o arquivo e imprime: sem rede, gravação, cron ou modelo. Ainda não há quem produza o `dia.json`: hoje ele é sintético.

A entrada é um objeto com até quatro listas. Seção ausente sai como "sem dado"; lista vazia é zero. Cada item tem exatamente estes campos, e texto livre é recusado sem ser repetido:

| Lista | Campos |
|---|---|
| `alertas` | `episodio` (`ep-1`), `entrega` (`pr-1` ou `issue-1`), `motivo` e `saida` do encaminhamento (sem `nada`), `responsavel` (`dono`, `chief`, `worker` ou `null`), `inicio`, `fim` (`null` se aberto) |
| `entregas` | `entrega`, `mesclada` e `criterio_provado` (hora ou `null`) |
| `intervencoes` | `intervencao` (`int-1`), `quem` (`dono` ou `chief`), `hora` |
| `rotinas` | `execucao` (`ex-1`), `rotina` (`rot-1`), `hora`, `sucesso` (`true` ou `false`) |

- Alertas com o mesmo `episodio` viram uma exceção, e esperas sobrepostas contam uma vez. A próxima ação é a saída mais urgente entre os abertos.
- A lista sai pelo tempo parado no recorte e, no empate, pelo tempo desde o começo, que inclui os alertas do episódio encerrados antes do recorte. Por isso o arquivo precisa trazê-los.
- Cada alerta vem uma vez, no estado final. Cópia idêntica é ignorada; o mesmo alerta aberto e depois encerrado contaria como dois.
- `criterio_provado` é quando o critério original da entrega foi comprovado. Prova objetiva basta, sem confirmação de ninguém. Mescla sozinha conta como ainda não verificada. Cada contagem usa a data do próprio evento: entrega provada antes e mesclada no recorte entra só em mescladas.

Um disparo só por dia, **não instalado**: depois que a retro se provar útil e houver quem gere o arquivo, uma unit `retro-diaria.service` (`Type=oneshot`) entra na linha `OnSuccess=` de `scripts/aprender/depois-da-coleta.conf`, ao lado de `voz-diaria.service`. A coleta diária a dispara, sem timer, cron ou job por PR.
