# Revisão de PR com arquivo protegido

`implement`, `review` e `implement-pr` podem alterar qualquer arquivo; a barreira fica na mescla.

## Quem dá o sim

Regra do dono, de 02/01 (#1704), sobre a de 01/01 (#1648): no pedido autorizado, só chega a ele a porta sem volta (`one-way`) com blast radius grande. O código é `scripts/freios/sim_no_pedido.py`, sempre o da principal.

Pedido é a PR de uma branch deste repo, aberta por quem tem escrita, ligada (pela branch `agent/issue-N-N` ou por `Refs`/`Closes`) a uma issue que recebeu `agent:implement` ou `fabrica:conserto` de quem tem escrita, ou que é tarefa de spec confirmada.

A origem muda quando se olha, não o que o sim cobre. Tarefa de spec ou mapa confirmado já foi pensada. Em issue avulsa e conserto, o implementador confere antes de construir se o pedido tem resultado claro, critério de pronto e nenhuma decisão em aberto; se faltar, pergunta na issue, uma vez, e não na mescla.

| Pedido autorizado, revisão CLEAN e checks verdes | O que acontece |
|---|---|
| Porta com volta, qualquer perigo, inclusive arquivo que decide a mescla | Entra sozinha |
| Porta sem volta, blast radius pequeno | Entra sozinha; o painel da volta mostra como desfazer |
| Porta sem volta, blast radius grande | A Fábrica tenta reduzir; se não der, pergunta ao dono uma vez, na tela de Decisões |

**Blast radius grande:** gastar dinheiro, publicar em nome do dono, apagar ou migrar dado sem cópia que volte, expor ou ampliar acesso a segredo.

**Quem declara:** o autor, no cartão (`Door`; `Blast Radius` começa por `pequeno` ou `grande`), e o revisor independente, no registro (`Door`, `Blast Radius` e a prova). Discordância ou falta de declaração conta como a opção mais grave. Porta com volta pede também `Desfazer` escrito.

**Marca do script,** que o modelo não derruba: sem volta e grande quando o diff acrescenta `secrets` ou permissão de escrita em `.github/`, acrescenta comando que apaga dado (ou o GitHub não mostra o diff de um arquivo que cresceu), ou mexe em arquivo que decide a mescla e apaga ou renomeia um teste de `PROVAM_AS_TRAVAS`.

**Medição** das 54 PRs da #1683 (`agent/issue-*`, da #1467 à #1647), em 02/01, com os corpos e os diffs reais: 2 chamariam o dono (#1542 e #1599, escrita nova em `.github/`); nenhum autor declarou `one-way`. A lista de arquivos chamava em 20. O revisor ainda não respondia a porta nessas PRs.

**Achado antes do sim:** FINDINGS vai ao conserto; a pergunta ao dono sai uma vez, no commit com CLEAN.

**Reduzir antes de perguntar:** quem implementa porta sem volta tenta uma vez (cópia antes de apagar, duas etapas, interruptor desligado, ensaio sem efeito, alcance menor) e a PR diz o que tentou. Não abre revisão extra.

**Arquivo que decide a mescla** (`DECIDEM_A_MESCLA`) entra sem pergunta, com os testes das travas verdes no check obrigatório `Freios`. O nome sozinho não chama o dono.

**PR de fora,** de fork ou sem issue autorizada continua como antes: `Door: one-way`, `Exige pessoa: sim` e, em `TRAVAS` de `rigor.py`, `.pi/`, `.mcp.json`, `.sandcastle/`, `AGENTS.md`, `CLAUDE.md`, `CODING_STANDARDS.md` e `.agents/skills/`, o `Sim do dono`.

Toda chamada numa PR, e a pergunta de protótipo, pesquisa ou diagnóstico numa issue, traz a linha `Decisão nova:`. Explore e triagem só pedem a conversa: o comentário já diz as decisões em aberto. Quando só falta escrever o `Desfazer`, não há decisão: a PR para no chief.

### Prova que só existe depois da mescla

No pedido autorizado, em vez do sim, o corpo traz `Primeiro caso real` e a volta escrita (`Desfazer` ou `Como desfazer`). Depois da mescla, `scripts/fabrica/conferencia.py` (`agent-conferir`) confere toda PR com `Primeiro caso real`, também a que só declara `Entrega: falta só a prova`:

- o resultado vem de um comentário `Conferência: passou` ou `Conferência: falhou`, de quem tem escrita; ou da primeira execução depois da mescla do fluxo citado em `Como conferir: fluxo <arquivo.yml>`;
- falhou: abre um `fabrica:conserto` e a PR que desfaz, que passa pela revisão como as outras;
- sem resultado em 3 dias: abre uma parada `agent:blocked` para o chief.

- O parecer vale mesmo quando o revisor consertou, também em arquivo grave ou de `DA_FABRICA` (regra do dono, de 01/01). Os commits dele saem no registro.
- A segunda revisão só existe no caso sério, decidido por `ultima_revisao.caso_serio`: o revisor consertou achado de Perigo 5, mudou código sem teste que a Fábrica viu falhar sem o conserto e passar com ele (em tela, também `.test.cjs`, `.test.mjs` ou `.test.ts` que a suíte já roda, ou teste de navegador; `prova_de_tela.py`), ou deixou um commit sem o Perigo declarado. Conserto só de Markdown ou de teste segue com os checks. Não há terceira.
- `.github/workflows/` e `.github/actions/` ainda dependem de o dono [ligar as chaves restritas à principal](../fabrica-chaves.md). Até lá a entrega que os altera é recusada inteira, com código da principal. Depois, `scripts/fabrica/mudanca_de_fluxo.py` segura só o que pede o dono ([abaixo](#fluxo-antes-de-publicar)).
- São protegidos (pedem o caminho rigoroso): tudo fora de `scripts/` e `docs/`, instruções, freios, mutação e `docs/agents/` (salvo imagem).

### Fluxo antes de publicar

`scripts/fabrica/mudanca_de_fluxo.py` compara o fluxo antes e depois. Pergunta ao dono quando há segredo ou permissão de escrita nova, gatilho trocado, ação de terceiros nova, mudança em quem aprova ou mescla, ou código da PR que pode rodar com chave; também com arquivo ilegível ou ação própria. Segue sem perguntar quando só muda `run-name` ou comentário, e quando nenhum item vale. Fluxo que roda num ramo com escrita, ou sem declarar só leitura, pergunta em qualquer outra mudança.

Segredo, environment e escrita contam por trabalho (`job`); sem `permissions`, vale como escrita. Trabalho que tem chave e baixa código (ponta da PR, `git fetch`, artefato) pergunta em qualquer mudança. Nome novo de trabalho igual ao de um check da mescla, ou montado por expressão, também pergunta. O script não lê o que os comandos chamados fazem por dentro: isso fica com a revisão.

## Caminho rigoroso

Vale para arquivo protegido e para `DA_FABRICA` (`.github/`, `.sandcastle/`, `scripts/fabrica/` e o restante da lista em `porteiro.py`). O código é `scripts/fabrica/travas.py` e `rigor.py`, sempre o da principal.

| Parecer do commit atual | O que o laço faz |
|---|---|
| FINDINGS com arquivo de `DA_FABRICA`, achado que o robô alcança | pede `agent:implement`, mesmo com `Exige pessoa: sim`; segue em "Liberação do conserto" |
| FINDINGS com arquivo de `DA_FABRICA`, achado que o robô não alcança | `agent:blocked` com o motivo; quem resolve é o chief (`travas.sem_robo`, #1321) |
| FINDINGS fora de `DA_FABRICA` | pede `agent:implement`, mesmo com `Exige pessoa: sim` se nenhum arquivo é protegido; segue em "Liberação do conserto" |
| Exige pessoa: sim ou dúvida, sem `Sim do dono`, nos demais casos | `agent:blocked` com o motivo; quem age é o chief. CLEAN a que só falta o sim ganha `needs-a-human` |
| CLEAN | mescla se todas as travas abaixo passarem |

As travas desta tabela e as abaixo que pedem o sim valem fora do pedido autorizado; nele manda "Quem dá o sim".

`Exige pessoa` trava a mescla, não o conserto. Depois do conserto, o `sim` dito num commit anterior (e a `dúvida`, em PR da Fábrica) continua pedindo o `Sim do dono` no head final. Fora do pedido autorizado, vão ao dono antes do conserto: `Door: one-way` e pergunta de produto.

Registro ilegível leva o parecer inteiro ao chief; achado em fluxo também, enquanto os fluxos estiverem fechados aos robôs.

### Alcance do `implement-pr`

Regra do dono, de 31/12: o `implement-pr` conserta tudo; a barreira fica na mescla. Uma proteção por caso:

Fora do pedido autorizado (ver "Quem dá o sim"):

| Arquivo | Para mesclar |
|---|---|
| `TRAVAS` de `rigor.py`, `.githooks/`, `.claude/`, `.github/` | `Sim do dono` |
| `scripts/freios/` e fluxos | `Sim do dono`: os checks rodam os do próprio ramo |
| `.pi/`, `.mcp.json`, `.sandcastle/` | `Sim do dono` |
| `.agents/skills/`, `AGENTS.md`, `CLAUDE.md`, `CODING_STANDARDS.md` | `Sim do dono` |
| achado de segurança | fecha como os outros, pelas regras de "Liberação do conserto". O detalhe nunca é publicado |

Quando o conserto pede o sim, antes do push `conserto.avisar` comenta na PR que o conserto pede o sim (se o comentário falhar, nada é publicado), com a frase do robô sobre o que aperta ou afrouxa. O pedido ao dono repete essa frase; sem ela, usa a linha `Muda` do corpo. A frase é só palavra do robô ou do autor.

### PR que só espera o sim

| Situação | Etiqueta `needs-a-human` |
|---|---|
| CLEAN, faltando só `Sim do dono` | posta pela Fábrica, no lugar de `agent:blocked` |
| `Sim do dono` na revisão oficial do head | retirada pela Fábrica; a PR segue para a mescla |
| head novo, em espera causada por trava | retirada pela Fábrica |
| conflito, marca `commit` (trava) | trocada por `agent:in-progress` até resolver |
| conflito, marca `sim` (produto ou `Exige pessoa`) | mantida: `espera_sim.solta_no_conflito` |
| posta por pessoa | mantida (`espera_sim.py`) |
| junção da `main` depois do sim, sem conflito ou com CLEAN da junção da Fábrica | o sim continua valendo (`scripts/freios/sim_herdado.py`) |

O dono disse sim? O chief roda `python3 scripts/crew.py sim <PR> "<fala do dono>"`. O comando copia risco, produto e achados do parecer CLEAN da ponta e grava `Sim do dono` nela. Recusa PR fechada, parecer ausente ou achado aberto. A Fábrica faz o resto, sem `crew.py mesclar`. O comando não retira `agent:blocked`.

Na junção, cada commit juntado precisa já estar na `main`. O sim continua num destes casos:

- sem conflito, e o resultado é o que o git produz sozinho;
- com o CLEAN da junção da Fábrica, sem mudança fora dos arquivos em conflito;
- com conflito e sem esse CLEAN, se a junção é da Fábrica, nenhum outro arquivo foi ajustado (`juncao_de_imports.py`) e cada arquivo em conflito é só os imports de um Python (a resolução soma os dos dois lados e não muda o resto) ou lista de código em `scripts/` igual à que o script soma sozinho (`listas_juntadas.py`).

Aí os registros e a prova do commit assinado passam a valer para a ponta, inclusive FINDINGS e "Correção do registro" feitos nele ou numa junção do caminho. Só vale para commit com o sim registrado.

### Liberação do conserto

Regra do dono, de 31/12. `conserto.py`, com código da principal, registra a liberação do commit novo e dispensa nova leitura do revisor quando:

- o commit publicado veio da própria execução do `agent-implement-pr` e ainda é o head;
- cada achado que segura a PR tem resposta `fechado`, com commit deste conserto e teste ou prova;
- o revisor não consertou nada sério antes dele, ou já houve a segunda revisão;
- achado de Perigo 4 ou 5 traz teste que a Fábrica rodou nos dois commits: falhava antes, passa agora. Mede `unittest` de `scripts/` e teste de tela que a suíte já roda (`prova_de_tela.py`).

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
- Se as linhas que a PR muda contra a principal são as mesmas de um commit aprovado, ela segue sozinha, seja de quem for o commit novo: conserto que a principal também fez e junção não viram pergunta. A comparação é das linhas postas e tiradas de cada arquivo, não da posição delas.
- Fora isso, commit sem aprovação nem pessoa, ou com achado de segurança aberto, recebe só um comentário ao chief. Vale também para texto ou teste que não mexe no arquivo de um achado que a última revisão mandou consertar.
- O código é `depois_das_revisoes.py` e `sem_terceira.py`.

## Junção da Fábrica

Regra do dono: conflito resolvido depois de aprovado não pede nova revisão. Depois do push do `agent-update-branch`, `juncao.py` registra o CLEAN do commit novo, com o revisor `junção da Fábrica (execução N)`, só quando:

- o commit anterior estava CLEAN (e, em arquivo de `DA_FABRICA`, de revisor independente);
- o commit novo é o merge da própria Fábrica entre esse commit e a principal, e ainda é o head;
- a junção não traz código novo, ou o job `prova` viu teste que falha sem ele e passa com ele, e a mudança da PR continua inteira. Senão, a PR segue para revisão; se já teve duas, vai ao dono ([atualização](atualizacao-de-ramo.md)).

Risco, Muda o produto e Exige pessoa vêm do parecer anterior. A prova do commit anterior também, pelo passo `Factory merge` da execução. Fora do pedido autorizado, arquivo de trava pede o `Sim do dono` no head novo.

- **Quando o revisor volta:** uma vez só, por conserto sério do revisor ou por código novo sem prova depois da primeira revisão (`scripts/fabrica/segunda.py`). Juntar a main, texto, etiqueta ou teste não é motivo: a PR para no chief e diz o que falta. O motivo sai na PR, e a leitura se limita à diferença desde o commit revisado.
- **Quando para no chief:** consertos esgotados (dois publicados, ou três rodadas sem publicar). O teto de revisões, sozinho, não põe `agent:blocked`. O que sobrou da segunda revisão ganha o último conserto: fechado com a prova pedida, a PR segue sem terceira revisão; sem ela, para aqui. Para também o conserto de código do revisor sem teste na segunda; se ela ainda tinha achado, o registro sai e a parada vem depois do último conserto.

**Só declarado pelo robô:** que o commit citado fecha mesmo um achado de Perigo até 3, e o resultado escrito em `Prova`.

Na entrega, `entrega.recusadas_na_entrega` (código da principal) recusa inteira a entrega com fluxo fechado aos robôs (`fluxos.py`), e a PR recebe um comentário com os arquivos. `agent-implement` não conta como revisor.

Travas do CLEAN. Valem para o head atual. A revisão não roda mutação (decisão do dono em 31/12): o worker ou o chief continuam pedindo à parte, e a falta dela não bloqueia.

- **Revisão independente.** Em PR com arquivo de `DA_FABRICA` basta uma, CLEAN na ponta (decisão do dono em 31/12). Depois de FINDINGS vale a liberação do conserto ou, se ela faltar, uma revisão CLEAN na ponta de quem não apontou achado nessa PR. Ficam fora da conta chief, autor, `agent-implement` e o registro que leva a linha `Sim do dono` (`rigor.independente`, também usado pelo Crew).
- **Sim do dono.** Fora do pedido autorizado, alterar os arquivos que seguram a própria mescla (a lista `TRAVAS` de `rigor.py`, que já inclui `SEMPRE` de `nivel.py`; renomeação vale pelos dois nomes) exige a autorização escrita do dono: revisão CLEAN da ponta com `Exige pessoa: sim` e a linha `Sim do dono`. Enquanto ela falta, o chief leva a pergunta a quem é dono. A lista de casos aceitos pela mutação (`scripts/mutar/equivalentes.json` e os `.json` diretos de `scripts/mutar/equivalentes/`) fica de fora, assim como o restante do classificador da #1321. Outro arquivo, subpasta ou extensão de `scripts/mutar/` segue na trava.
- **Prova** dos arquivos graves, checks verdes e os vetos de sempre. Vale qualquer um: revisão CLEAN da Fábrica (`scripts/freios/prova_da_fabrica.py`), seção "Prova real" ou registro manual.
  - **Conferido por código:** a execução citada é do `agent-review.yml`, desta PR, neste head (ou só com commits do revisor depois do que ela leu) e com base na principal; o job `publish` terminou bem; e o passo `Factory proof` rodou, o que só acontece com CLEAN e lista de provas.
  - **Só declarado no parecer:** execução dos comandos, resultados citados e suficiência das provas.
  - **Prova pendente:** se um robô pode produzir a prova antes do merge, vira achado e volta ao robô; se ela só existe depois do merge, segue "Prova que só existe depois da mescla".
  - PR que altera `.github/workflows/` ou `.github/actions/` só usa a marca se a execução citada foi `workflow_dispatch` na `main`, porque o YAML é o da principal. Vale para a revisão, o conserto conferido e a junção. Execução `pull_request` roda o YAML proposto: segue com prova no corpo. O sim segue "Quem dá o sim".
- **Link simbólico.** PR que traz link simbólico não mescla sozinha, mesmo com o nome comum: o laço consulta o modo na árvore do head e chama o chief.
- **Fluxo proposto.** Fluxo que ganha segredo ou escrita espera o sim do dono. O pedido avisa que os checks dela rodaram com o próprio fluxo proposto.

`agent:blocked` fica para falha de execução (`escolha_do_passo.sem_teto`), dúvida sobre pessoa, prova depois do merge sem o pedido que a dispense, veredito que não vale como achado e teto de consertos. O comentário diz o motivo e quem age.

- Instruções, skills, `.claude/` e `.mcp.json` são copiados da principal por `abrir_revisao.sh`, mesmo quando a proposta os apaga. Links novos viram texto.
- `.sandcastle/.env` não chega ao Claude: cada chamada para se ele for arquivo e repassa só as variáveis do agente (`without-env-file.ts`). Para ler a versão proposta, use `git show HEAD:<caminho>`.

**Limite.** Com `FABRICA_AMBIENTE` vazia, o evento `pull_request` executa o YAML proposto: alterar `agent-review.yml` permite executar outro fluxo com acesso às chaves do repositório, alcance que qualquer colaborador com escrita já tinha. [Ligar as chaves restritas à principal](../fabrica-chaves.md) fecha isso.
