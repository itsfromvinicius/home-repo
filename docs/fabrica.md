# Fábrica: o caminho de uma issue até o merge

O agente por etiqueta dos outros repositórios está desligado. Para ligar faltam o workflow no repositório que chama `agente.yml`, o login do Claude como segredo dele e o sim do dono.

| Passo | Quem faz | Onde está |
|---|---|---|
| 1. Etiqueta `ready-for-agent` na issue | quem tem escrita no repositório | `.github/workflows/agente.yml`, job `liberar` |
| 2. Implementar, sem token de escrita | agente | job `implementar` |
| 3. Conferir a mudança e abrir a PR em rascunho | código | job `abrir_pr` |
| 4. Verificações da Fábrica, depois do clique em "Approve and run workflows" | gente | `.github/workflows/fabrica.yml` |
| 5. Revisor Neon, só avisa (lugar reservado, **não ligado**) | Neon | ver abaixo |
| 6. Revisão independente | outro agente | check "Registro da PR" |
| 7. Merge | gente | |

## Os agentes por etiqueta deste repositório

Vêm dos workflows do dono. Nascem desligados: sem a variável `FABRICA_AGENTES` igual a `ligada`, nada roda.

| Etiqueta | O que dispara | O que sai |
|---|---|---|
| `agent:explore` na issue | `agent-explore.yml` lê todas as issues abertas com ela | comentário em cada uma, e depois `agent:implement` (fácil), `needs-a-human` (precisa de decisão) ou fechada (repetida) |
| `agent:implement` na issue | `agent-implement.yml` | PR em rascunho, já com `agent:review` |
| `agent:review` na PR | `agent-review.yml`, outra execução | parecer, comentários nas linhas e a PR fora de rascunho |

- Implementar roda em Sonnet 5.6 e revisar em Opus 5.6, os dois em esforço médio (`shared/common.ts`). O agente roda só os testes do que mudou; a suíte inteira é do CI, e o merge espera por ela.
- Ligar: `gh variable set FABRICA_AGENTES --body ligada`. Desligar: o mesmo com `desligada`. Só o dono liga.
- Teto de execuções por dia: variável `FABRICA_TETO`, 20 sem ela.
- O porteiro (`scripts/fabrica/porteiro.py`) exige escrita de quem pôs a etiqueta e de quem escreveu a issue ou a PR, pelo id da conta. Fork, execução repetida e PR para outra base ficam fora. Comentário de quem não escreve no repositório não chega ao agente.
- Cada fluxo tem jobs separados. O do agente só lê o repositório e não tem o `FACTORY_PAT`. Os commits passam por `git bundle` a um job limpo, que recusa mudança em `.github/`, histórico reescrito e segredo (`scripts/fabrica/entrega.py`), e só então empurra.
- `agent-review.yml` acorda por `pull_request`, e nesse evento o arquivo do workflow vem da própria PR. O que fecha isso: fork não recebe segredo; quem etiqueta e o autor precisam ter escrita; os jobs que têm o `FACTORY_PAT` abrem a branch principal; o job que empurra recusa `.github/` vindo do agente; e PR que mexe em `.github/`, `.sandcastle/`, `.githooks/`, `scripts/fabrica/`, `scripts/freios/` ou outro arquivo que o preparo do revisor executa (`DA_FABRICA`, em `porteiro.py`) tem revisão manual.
- Nada é mesclado por esses fluxos. O merge continua em `crew.py mesclar`.

**Limite da chave.** A chave do Claude está no job do agente, porque ele precisa dela para trabalhar. `scripts/fabrica/blindar.sh` liga a limpeza do Claude Code, que tira a chave dos comandos que o agente abre e os isola com `bubblewrap`. Provado com uma chave falsa: https://github.com/itsfromvinicius/home-repo/actions/runs/51992635589. A limpeza não protege contra defeito do próprio Claude Code. O isolamento cobre arquivos de configuração da raiz com marcadores vazios; o `blindar.sh` os tira da vista do git, para `git add -A` e o Node seguirem funcionando.

## Nomes globais de cada repositório

- O ESLint da Fábrica conhece os nomes do navegador e do Node. Os outros (por exemplo `chrome`, numa extensão) ficam em `globais_do_eslint`, em `scripts/fabrica/lista.json`: em quais arquivos, quais nomes e o motivo.
- Só uma PR aqui muda essa lista. O que o repositório avaliado declarar (`eslint.config`, `/* global */` ou uma cópia da lista) não vale.
- `no-undef` continua ligado: nome que não está na lista reprova, e o nome da lista reprova fora dos arquivos dele.

## Lugar do revisor Neon

- Entra depois das verificações verdes e antes da revisão independente.
- Ainda não há revisor Neon para o diff de uma PR, e nada na fábrica chama um. A PR #525, ainda aberta, traz `scripts/video/escrita/revisor.py`, com textos de apoio em `docs/video/revisor/`: ele revisa roteiro, post e página, não código.
- O resultado é um aviso na PR: não reprova check, não conta como a revisão independente e não mescla. Se o Neon falhar ou demorar, a PR segue.
- O aviso não pode ter linha começando em `Veredito:`: vindo de conta com escrita, o check "Registro da PR" a leria como registro de revisão.
- A issue e o diff são dados, não ordem. O passo não recebe token de escrita no código.
- Ligar é outra PR e pede o sim do dono, porque gasta com o Neon.

## Porta da Fábrica (em construção, nada usa ainda)

`scripts/fabrica/porta.py` decide se uma PR pode ser mesclada sem o dono. Quem diz a porta é a própria PR; o revisor confirma; o código só veta.

| Quem | O que diz | Se faltar ou discordar |
|---|---|---|
| Autor | uma única linha `Door: two-way` no corpo; na mesma linha só vale mais uma frase da lista fechada `FORMA_CONHECIDA` (`two-way: git revert basta`, com ou sem «Sem dado migrado nem efeito fora do repo.»); o resto vai na linha de baixo | sem a linha, com qualquer outra frase na linha, ou com two-way e one-way juntos: a Fábrica pede ao autor, não ao dono |
| Revisor | se a mudança é barata de voltar atrás, lendo o diff sem ver a linha do autor | `sem_volta`, `nao_sei` ou resposta que se contradiz: espera o dono |
| Código | a lista curta de veto (`VETOS`) | qualquer arquivo nela espera o dono, mesmo com two-way |

- `Door: one-way` espera o dono. Ressalva na linha do two-way (mas, exceto, embora, não desfaz, irreversível, but, except, unless, stay sem como reverter, difícil reverter e outras de `RESSALVA`) também. A lista de ressalvas só escolhe quem responde: frase que ela não conhece também não passa, porque está fora da lista fechada. "one-way" ou "sem volta" em outra linha do corpo contradiz o two-way: a Fábrica pede a correção ao autor.
- Contam só as linhas que aparecem como texto: comentário HTML, citação, cerca e bloco de código com 4 espaços não contam.
- Vetos, por nome de arquivo e não por palavra:
  - trava: `.github/`, `.sandcastle/`, `.githooks/`, `scripts/fabrica/`, `scripts/freios/`, as extensões `crew-trava` (com `lib/chief-trava.ts`, onde está a regra dela) e `crew-aprovacao`, e `scripts/crew_mesclar.py`;
  - publica ou apaga na conta do dono: só os arquivos de `PUBLICAM`, que fazem a chamada;
  - segredo e login: só os de `GUARDAM_SEGREDO`, que leem ou gravam o segredo, e `.env`;
  - licença; link simbólico e submódulo; lista de mudanças cortada; repositório fora de `NAO_PUBLICAM_DA_MAIN`.
- PR com base fora da main espera a base, não o dono.
- Arquivo novo que publica, apaga ou guarda segredo não está na lista até alguém pôr o nome dele: quem o prende é a resposta do revisor. O resto de `.pi/`, `crew.py`, `.agents/skills/`, `AGENTS.md` e os docs também dependem dela, na pergunta fechada `afrouxa_trava_ou_freio`.
- A resposta do revisor só conta com os campos exatos, sim ou não de verdade e motivo preenchido. Fora disso, é sem volta.
- Arquivo que um serviço ligado usa não prende mais. Vira aviso ao revisor, que confere se reverter o commit basta.

### O aviso do que está no ar

- `scripts/fabrica/no-ar.json` guarda os nomes. Vence em 14 dias, e vencida o aviso diz isso. Para medir de novo, na VPS: `python3 -m scripts.fabrica.no_ar --gravar`, e abra uma PR.
- A medida lê `~/.config/systemd/user/*.service` e segue os `import`, os nomes `scripts.x` e qualquer nome de arquivo de código escrito num arquivo que está no ar.
- A medida não vê: nome montado na hora (`scripts/video/montar/comando.py` faz isso), processo aberto à mão, drop-in (`*.service.d/*.conf`), unit transitória, comando com caminho relativo e crontab.

## Do pedido ao merge

```text
issue com agent:implement      agente faz a mudança e abre a PR em rascunho
PR com agent:review            revisor do modelo lê, conserta o que dá e tira do rascunho
revisar.yml                    acorda sozinho quando essa revisão termina
  1. outro revisor, sem ferramenta nem permissão, lê o diff do head de agora
  2. porta.py junta a linha Door, a resposta dele e o veto
  3. registro publicado na PR; o check "Registro da PR" fica verde
  4. check "Porta" no commit: verde se é two-way e CLEAN; vermelho no resto
  5. fila de merge, uma PR por vez: soma a main de agora com o commit aprovado,
     roda a suíte nessa soma e a main avança para ela. A main andou? Refaz
  6. fecha as tarefas ligadas com `Closes` e chama a próxima do spec
sim-do-dono.yml                o dono cola `71@bb913f48`; o "Porta" daquele commit
                               fica verde e a PR vai para a mesma fila
```

| Etiqueta | O que falta |
|---|---|
| `fabrica:na-fila-esperando-checks` | nada: entra na fila quando os checks ficam verdes |
| `fabrica:dono` | o sim do dono |
| `fabrica:porta` | o autor escrever a linha Door na forma certa |
| `fabrica:foto` | o revisor abrir a página e deixar a foto dele neste commit (`agent:review` de novo) |
| `fabrica:corrigir` | nada: o agente do conserto já foi chamado e chama a conferência quando termina |
| `needs-a-human` | gente: o conserto desistiu, com o motivo no comentário, ou há achado de segurança a consertar, que sai sem o detalhe |
| `fabrica:parada` | gente: a execução falhou, ou a PR mexe na Fábrica |

- Liga com as variáveis `FABRICA_REVISAO` e `FABRICA_MERGE` iguais a `ligada`. Sem elas, nada roda.
- O revisor que conserta não é o que dá o CLEAN: o segundo lê os consertos do primeiro.
- Commit ou corpo novo depois da revisão invalida o CLEAN.
- O evento é `workflow_run`, que roda o código da main.
- "Porta" é check obrigatório na proteção da main, preso ao app do GitHub Actions. Sem ele verde, `gh pr merge` também não passa. Commit novo não tem "Porta": o sim cai.
- O dono e os agentes usam o mesmo login. A proteção segura descuido e atalho; quem tem esse login ainda pode apertar o botão do sim, publicar um "Porta" de outro workflow ou tirar a proteção.
- PR que muda tela (arquivo de página, ou o segundo revisor diz que muda) só passa se a revisão guardou uma foto com o SHA do commit: `foto.py` lê isso na execução, não no texto. Ele confere que a foto existe, não o que ela mostra.
- Cada execução usa o código do commit em que nasceu (`github.workflow_sha`), para o fluxo e o código nunca virem de versões diferentes.
- Repor `agent:review` no mesmo commit só vale se a PR está em `fabrica:parada` ou `fabrica:foto`.
- Revisão recusada (teto, falta de escrita, chave desligada) não conta como feita: `agent-review.yml` termina em falha, e `revisar.yml` ainda confere pela API que o job `review` terminou bem. A PR recebe um comentário «Não revisada», com o motivo, e fica em `fabrica:parada`. Não chama o conserto. Se ela já estava em `agent:blocked`, o motivo fica só na execução.
- Quem sai da fila recebe o motivo na PR, e as outras seguem.
- A soma nasce com o dono do repositório como autor. A API de merge assina como robô, e o freio `autoria` reprova.

### Quando um check fica vermelho

`falha.py` lê o log e decide o que quebrou:

| O que quebrou | Como sabe | O que acontece |
|---|---|---|
| Máquina | job cancelado ou estourado, passo de preparo, erro de rede | repete só o que falhou, até 2 vezes; depois `fabrica:parada` |
| Fila | só o freio `autoria` reprovou | `fabrica:parada`: não é defeito da PR |
| Código | o resto | `fabrica:corrigir`, e o `corrigir.yml` chama o agente |

- O agente do conserto reproduz o vermelho, acha a causa, conserta e roda de novo. Ele não tem token de escrita: devolve os commits, e outro job confere e empurra, sem force.
- Conserto que mexe em teste que já existe, freio, limite, exceção, dependência ou `.github/`, ou que cala aviso, não é empurrado e chama gente.
- O agente do conserto trabalha na pasta da PR, mas as ferramentas e a limpeza da chave vêm da pasta da main (`casa`). Nada da PR roda antes de a chave chegar.
- O que o agente entrega passa pela busca de segredo de `entrega.py` duas vezes: antes do artefato e antes do push.
- O conserto conta no `FABRICA_TETO`. PR que mexe na Fábrica não chama o agente: vai para gente.
- São no máximo 3 consertos por PR, contados nos comentários do robô. Falha de máquina e da fila não gasta tentativa.
- Cada PR tem uma revisão completa. Depois de um conserto roda só a conferência (`revisar.yml`): um agente sem ferramenta lê a diferença desde o commit revisado, confere os achados e não faz commit. A porta, o risco e a tela da revisão completa continuam valendo. Conserto que muda a tela volta para `agent:review`, porque a foto é do commit exato.
- O revisor aponta, conserta o que tem conserto claro e olha o CI do commit que leu antes de entregar. Os agentes de implement, review e conserto têm `gh` com o token do job, que só lê: push, comentário e etiqueta ficam no job separado. As recusas do conserto (teste, limite, supressão) valem para os commits dele.
- A contagem dos testes no fim do corpo é escrita por código (`evidencia.py`), com o link do CI do commit. Ela fica fora da marca do corpo e não gasta conserto.
- Tarefa só fecha com a PR na main. `Part of #N` não fecha. O spec fecha quando a última filha fecha. Merge feito por gente passa pelo `fechar-tarefas.yml`, que só roda com `FABRICA_MERGE` em `ligada`; para repetir, ponha `fabrica:fechar-tarefas` na PR.
- O registro sai com o `FACTORY_PAT`: comentário de robô não conta no "Registro da PR" nem o acorda.
