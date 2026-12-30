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
| `agent:explore` na issue | `agent-explore.yml` lê todas as issues abertas com ela | comentário em cada uma, e depois `agent:implement` (fácil), `needs-a-human` (decisão ou resposta necessária), [Etapa pedida](#etapa-pedida) (`requested-step`) ou fechada (repetida) |
| `agent:implement` na issue | `agent-implement.yml`, depois do porteiro e da fila | PR pronta; a abertura pede `agent:review`; sem vaga ou com dependência aberta fica `agent:queued` |
| `agent:review` na PR | `agent-review.yml`, outra execução | parecer e comentários nas linhas, ou reaproveita o CLEAN válido do commit |
| `agent:implement` na PR | `agent-implement-pr.yml` | conserto na mesma PR e nova revisão |

- Ligar: `gh variable set FABRICA_AGENTES --body ligada`. Desligar: o mesmo com `desligada`. Só o dono liga.
- Para pedir revisão e armar a mescla, ligue também `FABRICA_REVISAO`. Desligar o fluxo não cancela pedidos que já chegaram ao GitHub.
- Teto de execuções por dia: variável `FABRICA_TETO`, 20 sem ela.
- O porteiro (`scripts/fabrica/porteiro.py`) exige escrita de quem pôs a etiqueta e de quem escreveu a issue ou a PR, pelo id da conta. Fork, execução repetida e PR para outra base ficam fora. Comentário de quem não escreve no repositório não chega ao agente.
- Cada fluxo tem jobs separados. O do agente só lê o repositório e não tem o `FACTORY_PAT`. Os commits passam por `git bundle` a um job limpo, que recusa mudança em `.github/`, histórico reescrito e segredo (`scripts/fabrica/entrega.py`), e só então empurra.
- `agent-review.yml` acorda por `pull_request`, e nesse evento o arquivo do workflow vem da própria PR. O que fecha isso: fork não recebe segredo; quem etiqueta e o autor precisam ter escrita; os jobs que têm o `FACTORY_PAT` abrem a branch principal; o job que empurra recusa `.github/` vindo do agente; e PR que mexe em `.github/`, `.sandcastle/`, `.githooks/`, `scripts/fabrica/`, `scripts/freios/` ou outro arquivo que o preparo do revisor executa (`DA_FABRICA`, em `porteiro.py`) tem revisão manual.
- O workflow que arma auto-merge usa `pull_request`, porque o GitHub barra `pull_request_target` em repositório público. Ele abre só a principal e não roda código da PR; o YAML vem do ramo, então mudar esse arquivo é caminho grave.

**Crew.** Para revisar ou corrigir `scripts/crew.py` e `scripts/crew_*`, o Porteiro confere ramo, assinatura no corpo e execução de `agent-implement.yml` por issue. `crew_mesclar.py` e os caminhos de `DA_FABRICA` continuam manuais, inclusive no nome antigo de um arquivo movido. Se o agente seguir o AGENTS e abrir a Mesa, os módulos da PR rodam dentro do comando isolado, não na preparação do job.

**Quem decide a mescla.** O GitHub exige Freios, Auditoria de dependências e Registro da PR. O Registro usa `scripts/freios/graves.py` da base, inclusive para o nome anterior de arquivos movidos. O porteiro de acesso ao agente não substitui esse check. Na Fábrica os arquivos enumerados e os modelos de chamada exigem prova completa. Medição e relatório não bastam. A trava de privacidade e suas dependências entram na lista. Fora de `.github/` e `.githooks/`, `test_*`, `*.test.ts` e `*.md` não tornam a PR grave.

**Limite da chave.** A chave do Claude está no job do agente, porque ele precisa dela para trabalhar. `scripts/fabrica/blindar.sh` liga a limpeza do Claude Code, que tira a chave dos comandos que o agente abre e os isola com `bubblewrap`. Provado com uma chave falsa: https://github.com/itsfromvinicius/home-repo/actions/runs/51992635589. A limpeza não protege contra defeito do próprio Claude Code. O isolamento cobre arquivos de configuração da raiz com marcadores vazios; o `blindar.sh` os tira da vista do git, para `git add -A` e o Node seguirem funcionando.

### A fila de implementações

Veja também a [simulação da seleção por dependências](agents/selecao-por-dependencia.md).

- A fila nasce desligada; sem `FABRICA_FILA=ligada`, o implementador segue o fluxo anterior. Só o dono liga.
- Ponha `agent:implement` na issue. Se faltar vaga, não roda o agente: a issue fica com `agent:queued`. Para tirar um pedido da fila, tire a etiqueta do pedido (`agent:queued` ou `agent:implement`).
- A fila reserva até três implementações e seis lugares no total. Cada implementação já ocupa o lugar da PR futura. Só contam PRs com revisão, conserto ou execução da Fábrica. Elas têm prioridade. Rascunhos ociosos, paradas e espera pela CI não ocupam vaga.
- `agent-promote-queued.yml` retoma as issues elegíveis pela ordem da primeira etiqueta. Uma dependência nativa aberta segura só a issue que depende dela; as outras podem passar. Uma volta a cada dez minutos também repõe eventos perdidos. A promoção usa o `FACTORY_PAT` já existente, porque uma etiqueta posta pelo `GITHUB_TOKEN` não dispara o implementador.
- A espera do grupo comporta cem jobs. A recuperação ignora etiquetas com menos de dois minutos e consulta as execuções pendentes antes de agir. A fila compara os dois últimos eventos de `agent:implement` do pedido. Uma execução bem-sucedida entre eles indica espera normal. Duas perdas seguidas resultam em `agent:blocked` e um aviso na issue. Pedidos com parada não reservam vaga.
- Um achado de PR (`scripts/fabrica/achado.py`) só é implementado depois que a PR entra na main. Se ela fechar sem entrar, a fila fecha o achado. Sem a fila, o porteiro recusa e a etiqueta precisa ser posta de novo.
- A fila roda só no GitHub Actions. O porteiro segue obrigatório e o job que executa o agente não recebe token de escrita.

### Verde mescla

- A data de abertura não importa. O fluxo avalia a PR no próximo evento, desde que esteja pronta para a main, venha deste repositório e o autor tenha permissão de escrita.
- O GitHub recebe o pedido de mescla após um revisor independente dar CLEAN para o SHA da ponta. O fluxo confere o parecer ao fim da revisão, após um conserto ou quando cai uma trava. Se o próprio revisor corrigir a PR e der PASS nos dois eixos, o CLEAN identifica a leitura inicial e vale para a ponta entregue, sujeita aos checks. Se o conserto tocar arquivo grave, `agent:blocked` chama o chief. Outros commits pedem nova leitura. Se apenas incorporar a main sem conflito, a PR aguarda outro CLEAN sem consumir uma rodada.
- Voltar a rascunho, bloquear ou receber push sem permissão de escrita desarma o pedido. O GitHub pode iniciar a mescla antes de processar o evento.
- Cada PR parada tem uma nota do bot com motivo, responsável e próxima ação. O dono decide sobre uma porta sem volta ou uma decisão de produto pedida na revisão. O chief cuida de impedimentos técnicos.
- Eventos da PR e resultados da CI atualizam o aviso. O fluxo preserva as etiquetas de parada mesmo com parecer favorável. A retirada manual permite nova avaliação.
- Em qualquer PR, declare `Door: two-way` ou `Door: one-way` uma única vez. `one-way` ou `Exige pessoa: sim` requer `Sim do dono` na revisão oficial do head atual. `agent:blocked`, `needs-a-human` e FINDINGS do head continuam barrando. O Registro roda de novo com mudança de corpo, etiqueta ou revisão. Um verde pede reexecução de vermelhos anteriores do mesmo head, sem substituir falha por sucesso à mão.
- No caso comum, o Registro não exige formulário completo nem parecer. A revisão é condição para armar a mescla. Com FINDINGS, há um conserto e uma conferência. Se falhar, o chief confere o log.
- No grave, o Registro exige também CLEAN e prova completa no SHA atual, independentemente da atenção indicada. Adiar a prova requer o sim registrado no mesmo SHA. Caminhos que o agente não pode abrir exigem revisão manual.
- Para registrar o sim no parecer oficial, o chief usa `python -m scripts.freios.registrar_na_pr revisao` com os argumentos usuais da PR e do head, mais `--exige-pessoa sim --sim-do-dono "palavras do dono" --publicar`. Não vale em comentário de issue, corpo, etiqueta ou outro SHA. O registro documenta o sim, não autentica a pessoa: a conta é compartilhada com a automação.
- A implementação não começa de novo se a issue tiver execução ativa marcada ou PR aberta da Fábrica, inclusive a alternativa do revisor. A marca órfã não impede uma nova tentativa. A entrega usa `Refs`; só `Entrega: integral <SHA completo do commit entregue>` permite `Closes`.

## Etapa pedida

Com `agent:explore`, pesquise, compare, meça ou prototipe sem implementar. Mock e entrevista só esperam o dono se dependerem de resposta. Jobs trocam arquivo e recusam campos reservados sem alterar o original. O publicador salva sem executar em `etapa/<issue>`, fora da principal. Veja pergunta, método, comandos, saída bruta, resultado e limites em `ETAPA.md`. Abra `prototipo.html` em cópia local.

Actions verifica segredos, não nomes, como nas PRs. O lote exige repo público, só texto público dos pedidos, só login do modelo no agente e outro job para publicar. Não envie listas privadas ao runner. Na VPS vale a trava completa.

Na issue, link do ramo e **Aprendizado:** “nenhuma” se nada mudar. Decisão de produto: pergunte ao dono (`needs-a-human`). Conclusão técnica clara: o criador do ramo abre um só pedido pelo fluxo usual, citando a issue inicial e ramo. Estudo fora de docs.

Ramo já criado ou falha depois? Confira comentário e pedido antes de repetir. Não apague o ramo. Se a criação falhar mas o GitHub confirmar o ramo exato, só essa issue recebe `agent:blocked`; o lote segue.

## Projeto novo

`python -m scripts.projeto_novo.gerador <pasta vazia> --sha <SHA inteiro> --intencao "..." --limite "..." --verificacao "..."` escreve cinco arquivos: `AGENTS.md`, a wiki (índice, contrato e primeira tarefa) e a chamada de `fabrica.yml`, só de leitura e sem segredos. Mostra a primeira tarefa e o recibo. Não instala, não chama nada de fora nem roda a verificação declarada. Atualizar o SHA é uma PR explícita no projeto. Prove com `python -m unittest scripts.projeto_novo.test_gerador`.

- O workflow central ainda não roda a verificação declarada: `fabrica.yml` só roda os Freios (sem os testes do projeto) e a auditoria.
- **Requisito antes de piloto:** proteger `wiki/`. Hoje `agente.py conferir` aceita mudança no contrato e no índice, e um agente poderia reescrever os próprios limites.
- **Requisito antes de piloto:** tratar o push que cria a `main`. Ele não tem commit anterior: o freio `autoria` reprova no CI e a auditoria não audita nada.
- Ligar num repositório real, com chave ou gasto, é outra decisão, do dono.

| Onde | Papel | PR pública |
|---|---|---|
| home-repo (plano central) | guarda o workflow e as regras; o projeto só aponta por SHA | não se aplica |
| Máquina do GitHub Actions (`ubuntu-24.04`) | execução descartável | só aqui |
| VPS | guarda dados pessoais; persistente | nunca |
| Máquina física | guarda dados pessoais; persistente | nunca |
| Pod | não há pod descartável definido neste repo | não, até ser definido e provado |

## Quanta máquina cada PR gasta

`python -m scripts.fabrica medir --desde 2026-12-28 --ate 2026-12-29` (limites inclusivos em UTC; converte horas com fuso, a data sozinha é meia-noite, sem `--ate` vai até agora). Só lê, pelo `gh`; `--json` para comparar antes e depois em dias parecidos.

- **Por PR mesclada:** todos os trabalhos e minutos do período (main, decisor, atualização de branch e PRs ainda abertas inclusive) divididos pelas PRs que entraram na main nele. A lista por passo separa quem gastou.
- **Espera:** do trabalho criado até ele começar. Inclui a espera pela vez no grupo de concorrência, não só a falta de máquina. Pulado ou cancelado sem máquina não conta. Trabalhos ainda na fila deixam os percentis provisórios: confira `sem_terminar`.
- **Pushes por PR:** commits diferentes que dispararam verificação da PR, contando a abertura.
- **Último commit até entrar:** da data do commit do head até o merge.
- Execução criada antes do período fica de fora, mesmo que rode dentro dele. Cada execução e cada PR custam ao menos uma chamada à API: prefira um dia por vez.

## Retro diária sem modelo

O comando `python -m scripts.fabrica retro` lê um arquivo local e mostra as esperas por entrega. Veja o [formato da entrada e o exemplo de uso](agents/retro-diaria.md).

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

## Main em que só o app da versão pula os checks

Para repositório em que um GitHub App empurra o commit da versão direto na main. Com a proteção antiga valendo para admin, o GitHub recusa esse push.

1. O dono cria o GitHub App, com escrita em Contents, e o instala só naquele repositório.
2. `python -m scripts.fabrica trocar-protecao <dono/repo> --app <App ID>` lê a proteção de hoje e mostra a troca. Não muda nada.
3. Só acrescente `--aplicar` após autorização do dono. O comando copia os checks para o ruleset e confere a resposta em nova leitura antes de remover a proteção clássica.

- O admin não entra na lista de quem pula. O app pula tudo no ruleset: os checks, o force push e apagar a branch.
- Se a proteção antiga tem algo que o ruleset não leva (revisão exigida, por exemplo), o comando para sem mudar nada.
- Se parar no meio, a proteção antiga continua valendo; rode de novo.
- Check novo entra direto no ruleset, no GitHub; rodar o comando de novo o mantém.
- `ligar` reconhece o ruleset e não recria a proteção antiga.
- Sem proteção antiga, `ligar` para com erro se o ruleset mira outra branch, tem exclusão ou não mira só a principal (`~DEFAULT_BRANCH`).

## Encaminhamento (em observação, nada usa ainda)

Em mapas, veja como [os recibos determinam a próxima etapa](agents/passo-do-mapa.md).

`scripts/fabrica/encaminhar.py` separa cada caso em `nada`, `esperar`, `recuperar`, `chief` ou `dono`. Não chama modelo, não envia e não grava. Quem chama entrega os fatos já conferidos (o módulo não lê texto livre) e guarda as chaves já vistas para `varrer`.

- Sem caso, versão, evidência ou motivo da lista: `nada`. Dependência aberta: `esperar`, sem perguntar.
- Acesso, gasto novo, publicação e irreversível: `dono`.
- `recuperar` só revisa, corrige ou reexecuta, com autorização registrada, sem execução ativa e dentro do teto de voltas. Reexecutar o Registro exige `CLEAN`; parecer que não é `CLEAN` nem `FINDINGS` não vale como conserto.
- A chave muda quando a saída, o motivo, a versão, a evidência ou `voltas` muda; quem chama soma uma volta a cada tentativa.
- Falha herdada esperando a causa, e escolha do dono, agrupam por `raiz` e `assinatura` sem olhar a evidência de cada caso: quem chama muda a `assinatura` quando a evidência comum muda.
- Não há conferência de consertos aqui: commit novo sem parecer pede `revisar`. A regra de que só o chief confere o conserto fica para a integração, antes de ligar as ações.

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
