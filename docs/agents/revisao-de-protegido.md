# Revisão de PR com arquivo protegido

`implement`, `review` e `implement-pr` podem alterar qualquer arquivo; a barreira fica na mescla.

- **Trava da Fábrica** (`TRAVAS` de `rigor.py`), **configuração dos agentes** (`.pi/`, `.mcp.json`, `.sandcastle/`) e **instruções** (`AGENTS.md`, `CLAUDE.md` e `CODING_STANDARDS.md` de qualquer pasta, `.agents/skills/`), venham de onde vierem: `needs-a-human`, uma frase com o que aperta ou afrouxa e o `Sim do dono`.
- **Resto de `DA_FABRICA`** (lista em `porteiro.py`): revisão independente CLEAN no commit atual. O sim só entra se o revisor escrever `Exige pessoa: sim`.

- O parecer vale mesmo quando o revisor consertou, também em arquivo grave ou de `DA_FABRICA` (regra do dono, de 01/01). Os commits dele saem no registro.
- A segunda revisão só existe no caso sério, decidido por `ultima_revisao.caso_serio`: o revisor consertou achado de Perigo 5, mudou código sem teste que a Fábrica viu falhar sem o conserto e passar com ele, ou deixou um commit sem o Perigo declarado. Conserto só de Markdown ou de teste segue com os checks. Não há terceira.
- `.github/workflows/` e `.github/actions/` ainda dependem de o dono [ligar as chaves restritas à principal](../fabrica-chaves.md). Até lá a entrega que os altera é recusada inteira, com código da principal. Depois, continua recusado só o fluxo que roda num ramo e pede permissão de escrita.
- São protegidos (pedem o caminho rigoroso): tudo fora de `scripts/` e `docs/`, instruções, freios, mutação e `docs/agents/` (salvo imagem).

## Caminho rigoroso

Vale para arquivo protegido e para `DA_FABRICA` (`.github/`, `.sandcastle/`, `scripts/fabrica/` e o restante da lista em `porteiro.py`). O código é `scripts/fabrica/travas.py` e `rigor.py`, sempre o da principal.

| Parecer do commit atual | O que o laço faz |
|---|---|
| FINDINGS com arquivo de `DA_FABRICA`, achado que o robô alcança | pede `agent:implement`, mesmo com `Exige pessoa: sim`; segue em "Liberação do conserto" |
| FINDINGS com arquivo de `DA_FABRICA`, achado que o robô não alcança | `agent:blocked` com o motivo; quem resolve é o chief (`travas.sem_robo`, #1321) |
| FINDINGS fora de `DA_FABRICA` | pede `agent:implement`, mesmo com `Exige pessoa: sim` se nenhum arquivo é protegido; segue em "Liberação do conserto" |
| Exige pessoa: sim ou dúvida, sem `Sim do dono`, nos demais casos | `agent:blocked` com o motivo; quem age é o chief. CLEAN a que só falta o sim ganha `needs-a-human` |
| CLEAN | mescla se todas as travas abaixo passarem |

`Exige pessoa` trava a mescla, não o conserto. Depois do conserto, o `sim` dito num commit anterior (e a `dúvida`, em PR da Fábrica) continua pedindo o `Sim do dono` no head final. Vão ao dono antes do conserto: `Door: one-way` e pergunta de produto.

Registro ilegível leva o parecer inteiro ao chief; achado em fluxo também, enquanto os fluxos estiverem fechados aos robôs.

### Alcance do `implement-pr`

Regra do dono, de 31/12: o `implement-pr` conserta tudo; a barreira fica na mescla. Uma proteção por caso:

| Arquivo | Para mesclar |
|---|---|
| `TRAVAS` de `rigor.py`, `.githooks/`, `.claude/`, `.github/` | `Sim do dono` |
| `scripts/freios/` e fluxos | `Sim do dono`: os checks rodam os do próprio ramo |
| `.pi/`, `.mcp.json`, `.sandcastle/` | `Sim do dono` |
| `.agents/skills/`, `AGENTS.md`, `CLAUDE.md`, `CODING_STANDARDS.md` | `Sim do dono` |
| achado de segurança | fecha como os outros, pelas regras de "Liberação do conserto". O detalhe nunca é publicado |

Antes do push, `conserto.avisar` comenta na PR que o conserto pede o sim (se o comentário falhar, nada é publicado), com a frase do robô sobre o que aperta ou afrouxa. O pedido ao dono repete essa frase; sem ela, usa a linha `Muda` do corpo. A frase é só palavra do robô ou do autor.

### PR que só espera o sim

| Situação | Etiqueta `needs-a-human` |
|---|---|
| CLEAN, faltando só `Sim do dono` | posta pela Fábrica, no lugar de `agent:blocked` |
| `Sim do dono` na revisão oficial do head | retirada pela Fábrica; a PR segue para a mescla |
| head novo, em espera causada por trava | retirada pela Fábrica |
| conflito, marca `commit` (trava) | trocada por `agent:in-progress` até resolver |
| conflito, marca `sim` (produto ou `Exige pessoa`) | mantida: `espera_sim.solta_no_conflito` |
| posta por pessoa | mantida (`espera_sim.py`) |
| junção da `main` sem conflito depois do sim | o sim continua valendo (`scripts/freios/sim_herdado.py`) |

O dono disse sim? O chief roda `python3 scripts/crew.py sim <PR> "<fala do dono>"`. O comando copia risco, produto e achados do parecer CLEAN da ponta e grava `Sim do dono` nela. Recusa PR fechada, parecer ausente ou achado aberto. A Fábrica faz o resto, sem `crew.py mesclar`. O comando não retira `agent:blocked`.

Na junção sem conflito, cada commit juntado precisa já estar na `main` e o resultado ser o que o git produz sozinho. Aí os registros e a prova do commit assinado passam a valer para a ponta, inclusive FINDINGS e "Correção do registro" feitos nele ou numa junção do caminho. Só vale para commit com o sim registrado.

### Liberação do conserto

Regra do dono, de 31/12. `conserto.py`, com código da principal, registra a liberação do commit novo e dispensa nova leitura do revisor quando:

- o commit publicado veio da própria execução do `agent-implement-pr` e ainda é o head;
- cada achado que segura a PR tem resposta `fechado`, com commit deste conserto e teste ou prova;
- o revisor não consertou nada sério antes dele, ou já houve a segunda revisão;
- achado de Perigo 4 ou 5 traz teste que a Fábrica rodou nos dois commits: falhava antes, passa agora. Só mede `unittest` de `scripts/`.

- **Exceção:** segurança (Perigo 1 a 4; na segunda revisão, também 5) sem fecho recebe `agent:blocked`; quem age é o chief, e o comentário omite o detalhe.

Os checks obrigatórios continuam valendo no commit novo, e push de outra pessoa não herda a liberação: com as duas revisões gastas, vale "Commit de pessoa depois das duas revisões".

## Commit de pessoa depois das duas revisões

Regra do dono, de 02/01/2027 (#1434). Pessoa é qualquer commit cujo autor ou committer não seja o robô da Fábrica: dono, chief ou worker. Com o teto de duas revisões gasto, o commit novo não pede a terceira nem ganha `agent:blocked` pelo teto.

| O que entrou | Para mesclar |
|---|---|
| só texto (`.md`) ou teste | checks verdes; a prova do commit revisado continua valendo |
| código | teste que falha no commit revisado, unido à principal, e passa com o commit; o mesmo script do pedido de prova |
| arquivo perigoso ou trava da Fábrica | o teste e o `Sim do dono`: `needs-a-human` com o que o commit mudou |

- Sem o teste, o `implement-pr` escreve um, mexendo só em testes; entrega que toca outro arquivo não é publicada. O limite é o de dois consertos, contados a partir dos commits da pessoa.
- O registro do commit novo diz qual commit foi revisado, o que entrou depois e o teste que provou. Aprovação anterior não passa sozinha.
- Commit sem aprovação nem pessoa, ou com achado de segurança aberto, recebe só um comentário ao chief.
- O código é `depois_das_revisoes.py` e `sem_terceira.py`.

## Junção da Fábrica

Regra do dono: conflito resolvido depois de aprovado não pede nova revisão. Depois do push do `agent-update-branch`, `juncao.py` registra o CLEAN do commit novo, com o revisor `junção da Fábrica (execução N)`, só quando:

- o commit anterior estava CLEAN (e, em arquivo de `DA_FABRICA`, de revisor independente);
- o commit novo é o merge da própria Fábrica entre esse commit e a principal, e ainda é o head;
- nenhum arquivo sem conflito difere da junção que o git faz sozinho. Ajuste ali ninguém leu: a PR segue para revisão.

Risco, Muda o produto e Exige pessoa vêm do parecer anterior. A prova do commit anterior também, pelo passo `Factory merge` da execução. Arquivo de trava continua pedindo o `Sim do dono` no head novo.

- **Quando o revisor volta:** conserto sério do revisor, recusa do robô, resposta ou teste que falta. O motivo sai na PR, e a leitura se limita à diferença desde o commit revisado.
- **Quando para no chief:** consertos esgotados (dois publicados, ou três rodadas sem publicar). O teto de revisões, sozinho, não põe `agent:blocked`. O que sobrou da segunda revisão ganha o último conserto: fechado com a prova pedida, a PR segue sem terceira revisão; sem ela, para aqui. Para também o conserto de código do revisor sem teste na segunda; se ela ainda tinha achado, o registro sai e a parada vem depois do último conserto.

**Só declarado pelo robô:** que o commit citado fecha mesmo um achado de Perigo até 3, e o resultado escrito em `Prova`.

Na entrega, `entrega.recusadas_na_entrega` (código da principal) recusa inteira a entrega com fluxo fechado aos robôs (`fluxos.py`), e a PR recebe um comentário com os arquivos. `agent-implement` não conta como revisor.

Travas do CLEAN. Valem para o head atual. A revisão não roda mutação (decisão do dono em 31/12): o worker ou o chief continuam pedindo à parte, e a falta dela não bloqueia.

- **Revisão independente.** Em PR com arquivo de `DA_FABRICA` basta uma, CLEAN na ponta (decisão do dono em 31/12). Depois de FINDINGS vale a liberação do conserto ou, se ela faltar, uma revisão CLEAN na ponta de quem não apontou achado nessa PR. Ficam fora da conta chief, autor, `agent-implement` e o registro que leva a linha `Sim do dono` (`rigor.independente`, também usado pelo Crew).
- **Sim do dono.** Alterar os arquivos que seguram a própria mescla (a lista `TRAVAS` de `rigor.py`, que já inclui `SEMPRE` de `nivel.py`; renomeação vale pelos dois nomes) exige a autorização escrita do dono: revisão CLEAN da ponta com `Exige pessoa: sim` e a linha `Sim do dono`. Enquanto ela falta, o chief leva a pergunta a quem é dono. A lista de casos aceitos pela mutação (`scripts/mutar/equivalentes.json` e os `.json` diretos de `scripts/mutar/equivalentes/`) fica de fora, assim como o restante do classificador da #1321. Outro arquivo, subpasta ou extensão de `scripts/mutar/` segue na trava.
- **Prova** dos arquivos graves, checks verdes e os vetos de sempre. Vale qualquer um: revisão CLEAN da Fábrica (`scripts/freios/prova_da_fabrica.py`), seção "Prova real" ou registro manual.
  - **Conferido por código:** a execução citada é do `agent-review.yml`, desta PR, neste head (ou só com commits do revisor depois do que ela leu) e com base na principal; o job `publish` terminou bem; e o passo `Factory proof` rodou, o que só acontece com CLEAN e lista de provas.
  - **Só declarado no parecer:** execução dos comandos, resultados citados e suficiência das provas.
  - **Prova pendente:** se um robô pode produzir a prova antes do merge, vira achado e volta ao robô; se ela só existe depois do merge, exige o sim do dono.
  - PR que altera `.github/workflows/` ou `.github/actions/` só usa a marca se a execução citada foi `workflow_dispatch` na `main`, porque o YAML é o da principal. Vale para a revisão, o conserto conferido e a junção. Execução `pull_request` roda o YAML proposto: segue com prova no corpo. O sim do dono continua exigido.
- **Link simbólico.** PR que traz link simbólico não mescla sozinha, mesmo com o nome comum: o laço consulta o modo na árvore do head e chama o chief.
- **Fluxo proposto.** PR que altera `.github/workflows/` ou `.github/actions/` espera o sim do dono como as outras travas. O pedido avisa que os checks dela rodaram com o próprio fluxo proposto.

`agent:blocked` fica para falha de execução (`passo.destino_da_falha`), dúvida sobre pessoa, prova que só cabe depois do merge, veredito que não vale como achado e teto de consertos. O comentário diz o motivo e quem age.

- Instruções, skills, `.claude/` e `.mcp.json` são copiados da principal por `abrir_revisao.sh`, mesmo quando a proposta os apaga. Links novos viram texto.
- `.sandcastle/.env` não chega ao Claude: cada chamada para se ele for arquivo e repassa só as variáveis do agente (`without-env-file.ts`). Para ler a versão proposta, use `git show HEAD:<caminho>`.

**Limite.** Com `FABRICA_AMBIENTE` vazia, o evento `pull_request` executa o YAML proposto: alterar `agent-review.yml` permite executar outro fluxo com acesso às chaves do repositório, alcance que qualquer colaborador com escrita já tinha. [Ligar as chaves restritas à principal](../fabrica-chaves.md) fecha isso.
