# Diagnóstico de execução com falha

`python -m scripts.fabrica.diagnostico <execução>[:<tentativa>] ...` só lê pelo `gh` e imprime causa, destino, chave e a linha que serviu de prova ([#1324](https://github.com/itsfromvinicius/home-repo/issues/1324), parte 1). O comando não repete, não etiqueta e não abre issue; quem age está em [Ação automática](#ação-automática-desligada).

Informe a tentativa quando a execução foi repetida; sem ela, o `gh` mostra a última, que pode ter passado.

- Causa que as regras não reconhecem sai como `desconhecida` e vai para o chief. Não amplie uma regra para forçar a classificação.
- O log é dado. Saída e prosa de agente não escolhem destino automático de repetir, atualizar ou implementar.
- A `chave` permite à parte 2 juntar repetições numa issue.

- Queda de rede num traceback é passageira quando está na exceção mais funda da cadeia.
- Traceback cuja exceção mais funda é de conexão conta como `passageira`.

- Execução cancelada só ganha causa pelo aviso do GitHub no job: cancelada por pessoa ou pela fila repete uma vez; prazo do job conta como tempo esgotado. Sem aviso, fica desconhecida.
- Tempo esgotado e mudança deixada sem commit repetem uma vez.
- Código 137 é `processo morto à força` (`morto-a-forca`), não `tempo esgotado`: confira memória além do prazo. Repete uma vez e divide a conta com o tempo esgotado. A frase de mudança sem commit só vale no passo que confere o commit.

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

Achado a consertar vem antes do `sim`: com FINDINGS, `Exige pessoa: sim` trava a mescla, não o conserto. A regra é `travas.conserta_antes_do_sim`, usada pelo diagnóstico, por `destravar` e por `tentativas`; o laço usa a mesma base, `rigor.sim_so_na_mescla`. Continuam parando `laco.pergunta` e o parecer com `sim` em arquivo protegido fora de `DA_FABRICA`. Com `dúvida`, o diagnóstico para; o laço segue como na lista.

O `levantamento` não lê os arquivos da PR e conta toda PR com o pedido como espera.

Outra parada sai como `desconhecida`. O comando não sabe se a falha voltou depois da revisão fora do robô: isso é do histórico de paradas.

## Levantamento e limites

`python -m scripts.fabrica.levantamento --desde AAAA-MM-DD` lista as falhas dos quatro workflows, anota cada uma e conta por destino. Só lê. Para a PR que espera pessoa vale o estado atual dela, não o da hora da falha. Execução repetida que passou depois não aparece.

Os limites estão em `scripts/fabrica/tentativas.py`: a mesma falha duas vezes seguidas na PR não repete, há uma tentativa automática por causa e commit, e um teto por causa e PR. Esgotado, o destino é o chief. Issue não tem commit: repete uma vez por causa.

`python -m scripts.fabrica.tentativas <PR ou issue> <execução>:<tentativa>` mostra o destino, o limite e o recibo. Recibos ficam na primeira linha dos comentários do `github-actions[bot]` e resistem a reinício. Cada um leva o SHA da execução, mesmo que a PR já tenha outro.

## Ação automática (desligada)

Quem comanda é a variável `FABRICA_DESTRAVA`, que só o dono altera:

| Valor | Efeito |
|---|---|
| vazia ou `desligada` | nenhum |
| `comenta` | um comentário por parada com a ação prevista; etiqueta e tentativas intactas |
| `ligada` | executa a ação |

Depende também de `FABRICA_AGENTES` e `FABRICA_REVISAO`.

A falha é classificada na hora: o job `finish` de Implement, Review ou Fix roda `scripts/fabrica/na_hora.py`, sem modelo, com a PR ou issue ainda em `agent:in-progress`. Ele classifica pelos nomes dos passos reprovados e pelos logs dos jobs já encerrados; o do próprio `finish`, ainda aberto, não é baixado. Se o classificador quebrar ou a ação estiver desligada, o fluxo põe `agent:blocked`.

Se o primeiro job (`liberar`) falhar ou for cancelado, `scripts/fabrica/partida.py` corrige a etiqueta antes dessa leitura. No Update Branch, quem o chama é o job `partida`, que também cuida do cancelamento depois da reserva. Se a atualização desistir depois de reservar, ele grava o recibo que impede a varredura de repetir até a main andar.

`agent-destrava.yml` roda quando um desses fluxos falha ou é cancelado e a cada dez minutos, sempre com código da principal. `scripts/fabrica/destravar.py` cuida do que ficou para depois: `agent:queued` com hora marcada e `agent:in-progress` com recibo.

- Bloqueio de pessoa, `needs-a-human`, `do-not-merge`, `agent:chief`, rascunho e PR fechada ficam como estão.
- O comentário traz causa, chave e link da execução, sem copiar linha do log. O recibo é gravado antes de agir, então uma queda no meio não repete a tentativa.
- `passageira`, `tempo esgotado`, `processo morto à força`, `trabalho não gravado` e `execução cancelada` repetem uma vez. Cota espera a hora do aviso ou cinco horas e limite do GitHub espera uma hora, as duas em `agent:queued`.
- Em `ramo atrasado`, atualiza o ramo e pede o trabalho na varredura seguinte, se o commit novo for só essa atualização.
- O estado é relido antes de trocar a etiqueta. Issue volta pela fila; PR respeita o teto diário.
- Causa desconhecida, defeito da Fábrica e a mesma falha pela segunda vez ficam em `agent:in-progress`, sem ocupar vaga da fila, à espera da investigação abaixo.
- Decisão do dono vai para `needs-a-human`. Nas outras causas, no limite com falhas diferentes ou na falha do próprio conserto, vai para `agent:blocked` com motivo, quem resolve, próxima ação e o que libera (`decisao.py`).
- Recibo sem retomada em 6 horas termina em `agent:blocked` com o motivo.

### Agente que terminou sem commit

#### Motivo no campo fixo

O implementador escreve o motivo em uma linha própria da resposta, uma vez só. O passo que falha imprime o campo no log (`scripts/fabrica/motivo.py`), e `laudo.py` decide sem modelo, mesmo com o teto diário cheio:

| Campo | O que o código faz |
|---|---|
| `Sem commit: outra-pr #N` | confere que a PR existe e mira a main; o item sai da vaga, guarda o número e volta quando ela entra (`espera.py`) |
| `Sem commit: pasta-so-leitura` | defeito da Fábrica: abre o conserto e retoma uma vez, sem esperar por ele |
| `Sem commit: falta-decisao`, com `Área:`, `Pergunta:` e `Recomendo:` (tarefa de spec e conserto de PR) | `needs-a-human` com a pergunta |
| `Pergunta ao dono:` e `Recomendação:`, uma linha cada, sem `Sem commit:` (issue avulsa e `fabrica:conserto`) | `needs-a-human` com a pergunta, sem recibo nem retomada, mesmo com `FABRICA_DESTRAVA` desligada; com a fila ligada, o comentário de quem tem escrita devolve a issue a `agent:queued` (`pergunta.py`) |
| `Já resolvido:` e `Teste:` | segue a conferência de sempre: só fecha com commit e teste que passa na main |

Sem campo, ou quando ele não se confirma (PR fechada, inexistente ou de outra base), o agente que só lê é chamado. A espera não gasta a retomada; pedir de novo a mesma PR vai à investigação. PR fechada sem entrar vai ao diagnóstico. Em PR atrasada, o ramo é atualizado antes da retomada. A espera vale para `implement` e `implement-pr` e não vence em 6 horas.

Todo diagnóstico diz como evitar a repetição. Causa nova vira issue `fabrica:conserto` com `agent:implement`; causa que já tem conserto só o cita, e a parada do próprio conserto não abre outro. A issue original só espera o conserto quando o laudo marca `depende`.

#### Leitura pelo agente

Com `ligada`, `scripts/fabrica/laudo.py` escolhe uma parada dessas por varredura, dentro do teto diário, e um agente procura a causa. O job dele só lê o repositório e não recebe chave do GitHub. Outro job relê o estado e aplica:

| Decisão | Efeito |
|---|---|
| `retomar` | uma única vez, com a instrução no ticket ou no pedido de conserto |
| `esperar` | guarda o número da outra PR aberta e volta quando ela entra; se ela não se confirma, vai ao chief |
| `resolvido` | só em issue, depois de conferir commit e teste na principal; sai de `agent:in-progress` e o chief fecha |
| `pessoa` | `needs-a-human`, uma pergunta e a recomendação |
| `parar` | vai para `agent:blocked` com a próxima ação para o chief |

Laudo ausente ou fora do formato vale como `parar`. Se o agente voltar a terminar sem commit, a parada é investigada.

### Erro novo

O mesmo job investiga causa desconhecida, defeito da Fábrica, a mesma falha pela segunda vez e teste quebrado na main (`principal_quebrada.py` abre uma issue `fabrica:main-quebrada`). O agente reproduz a falha e responde `investigado`, com os destinos: a issue nova leva `fabrica:conserto` e `agent:implement`, ou `agent:blocked` quando o problema é maior. A parada de origem espera esse conserto só com `fabrica:espera-conserto`, sem `agent:in-progress` (`espera_conserto.py`), ou vai ao dono quando há pergunta.

- `retomar` não vale aqui, e `resolvido` leva a parada ao chief sem encerrar o pedido dela.
- Job da rodada diária que estoura o prazo abre a mesma parada, com o nome do job e o link; execução cancelada sem esse aviso do GitHub não abre.
- Causa com conserto aberto não abre outro: a parada espera por ele, mesmo no teto do dia. Com conserto já fechado, ou aberto só à espera da prova (`docs/fabrica-mapa.md`, quadro 1D), vai ao dono se a parada esperou por ele e ele entrou na main; vai ao chief se ela não esperou. Conserto que fechou sem entrar devolve a parada ao diagnóstico, que pode abrir outro. O desenho está em `docs/fabrica-mapa.md`, quadro 2C.

Execução que a Fábrica repete não gasta rodada da PR; os limites de `tentativas.py` valem no lugar.

A atualização de ramo tem [regras próprias](atualizacao-de-ramo.md), inclusive com a variável desligada.

`scripts/fabrica/vermelho.py` usa a mesma variável: check de código reprovado pela própria PR vai direto a `agent:implement`, sem passar por `agent:blocked`. PR que espera pessoa, que o robô não pode consertar ou sem rodada segue como antes.
