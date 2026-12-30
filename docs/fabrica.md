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
| `agent:explore` na issue | `agent-explore.yml` lê todas as issues abertas com ela | comentário em cada uma, e depois `agent:implement` (fácil), `needs-a-human` (precisa de decisão, ou só pede uma Etapa pedida: rota `requested-step`) ou fechada (repetida) |
| `agent:implement` na issue | `agent-implement.yml`, depois do porteiro e da fila | PR em rascunho, já com `agent:review`; sem vaga ou com dependência aberta fica `agent:queued` |
| `agent:review` na PR | `agent-review.yml`, outra execução | parecer e comentários nas linhas, ou reaproveita o CLEAN válido do commit |
| `agent:implement` na PR | `agent-implement-pr.yml` | conserto na mesma PR e nova revisão |

- Ligar: `gh variable set FABRICA_AGENTES --body ligada`. Desligar: o mesmo com `desligada`. Só o dono liga.
- O laço da revisão (`agent-loop.yml`) pede ainda `FABRICA_REVISAO` igual a `ligada`; o merge pede também `FABRICA_MERGE` igual a `ligada` e a opção "Allow auto-merge" do repositório.
- Teto de execuções por dia: variável `FABRICA_TETO`, 20 sem ela.
- O porteiro (`scripts/fabrica/porteiro.py`) exige escrita de quem pôs a etiqueta e de quem escreveu a issue ou a PR, pelo id da conta. Fork, execução repetida e PR para outra base ficam fora. Comentário de quem não escreve no repositório não chega ao agente.
- Cada fluxo tem jobs separados. O do agente só lê o repositório e não tem o `FACTORY_PAT`. Os commits passam por `git bundle` a um job limpo, que recusa mudança em `.github/`, histórico reescrito e segredo (`scripts/fabrica/entrega.py`), e só então empurra.
- `agent-review.yml` acorda por `pull_request`, e nesse evento o arquivo do workflow vem da própria PR. O que fecha isso: fork não recebe segredo; quem etiqueta e o autor precisam ter escrita; os jobs que têm o `FACTORY_PAT` abrem a branch principal; o job que empurra recusa `.github/` vindo do agente; e PR que mexe em `.github/`, `.sandcastle/`, `.githooks/`, `scripts/fabrica/`, `scripts/freios/` ou outro arquivo que o preparo do revisor executa (`DA_FABRICA`, em `porteiro.py`) tem revisão manual.
- Sem as chaves do laço, a revisão por si só não mescla.

**Crew.** Para revisar ou corrigir `scripts/crew.py` e `scripts/crew_*`, o Porteiro confere ramo, assinatura no corpo e execução de `agent-implement.yml` por issue. `crew_mesclar.py` e os caminhos de `DA_FABRICA` continuam manuais, inclusive no nome antigo de um arquivo movido. Se o agente seguir o AGENTS e abrir a Mesa, os módulos da PR rodam dentro do comando isolado, não na preparação do job.

No laço, `scripts/fabrica/porta_crew.py` reserva módulos sensíveis, novos e `scripts/crew.py` para uma pessoa. A atenção (BAIXA, MÉDIA ou ALTA) não autoriza nem impede a mescla sozinha. Exige-se Door two-way, prova concluída (head e relato em Prova real; a frase `PROVADO 100% REAL` é opcional), CLEAN independente no mesmo commit e checks verdes. O autor e cada revisão desse head precisam dizer `Muda o produto: não` (inclui experiência do usuário; registrador: `--muda-produto não`). Cada parecer precisa também dizer `Exige pessoa: não` (`--exige-pessoa não`), e o cartão deve declarar `Falta provar: nada` e `Tela: não muda`. Dúvida, divergência, ausência ou prova adiada exigem pessoa. Os vetos por caminho em `mescla_provada.py`, `porta.py` e `porteiro.py` prevalecem sobre as declarações, inclusive em renomes: dinheiro, publicação, segredos, permissões e a própria decisão de mescla. Confira com `python -m unittest scripts.fabrica.test_crew scripts.fabrica.test_passo`.

**Limite da chave.** A chave do Claude está no job do agente, porque ele precisa dela para trabalhar. `scripts/fabrica/blindar.sh` liga a limpeza do Claude Code, que tira a chave dos comandos que o agente abre e os isola com `bubblewrap`. Provado com uma chave falsa: https://github.com/itsfromvinicius/home-repo/actions/runs/51992635589. A limpeza não protege contra defeito do próprio Claude Code. O isolamento cobre arquivos de configuração da raiz com marcadores vazios; o `blindar.sh` os tira da vista do git, para `git add -A` e o Node seguirem funcionando.

### A fila de implementações

- A fila nasce desligada; sem `FABRICA_FILA=ligada`, o implementador segue o fluxo anterior. Só o dono liga.
- Ponha `agent:implement` na issue. Se faltar vaga, não roda o agente: a issue fica com `agent:queued`. Para tirar um pedido da fila, tire a etiqueta do pedido (`agent:queued` ou `agent:implement`).
- Os limites ficam em `scripts/fabrica/fila.py`: no máximo três implementações em andamento; não se abre trabalho que passe de seis PRs pendentes, contando espaço para as implementações que ainda vão abrir PR. Revisão e conserto de PR têm preferência pelas vagas. Uma PR sai da conta quando não está em rascunho nem em trabalho, o head tem CLEAN, os checks do laço estão verdes e o GitHub não indica conflito nem base defasada.
- `agent-promote-queued.yml` retoma as issues elegíveis pela ordem da primeira etiqueta. Uma dependência nativa aberta segura só a issue que depende dela; as outras podem passar. Uma volta a cada dez minutos também repõe eventos perdidos. A promoção usa o `FACTORY_PAT` já existente, porque uma etiqueta posta pelo `GITHUB_TOKEN` não dispara o implementador.
- Um achado de PR (`scripts/fabrica/achado.py`) só é implementado depois que a PR entra na main. Se ela fechar sem entrar, a fila fecha o achado. Sem a fila, o porteiro recusa e a etiqueta precisa ser posta de novo.
- A fila roda só no GitHub Actions. O porteiro segue obrigatório e o job que executa o agente não recebe token de escrita.

### O laço da revisão

Para incluir uma PR aberta, mesmo de um ramo `pi/*`, ponha `agent:review` ou `agent:implement`. O ramo tem de ser deste repositório, com destino à principal. O porteiro deixa `agent:loop` na PR durante as trocas de etiqueta. A marca sozinha não basta: a cada decisão o laço confere no histórico do GitHub quem pôs a última etiqueta de trabalho e exige escrita dessa conta e do autor. O nome do ramo e o corpo não dão autorização. Sem entrada, nem CI vermelho dispara trabalho.

Tire a sua PR do rascunho antes de etiquetar. Só o rascunho que a implementação abre em resposta a uma issue sai desse estado na revisão original. O laço nunca torna uma PR pronta nem mescla rascunhos.

A cada fim de `Freios`, do Registro, da revisão ou do conserto, `scripts/fabrica/passo.py` lê a PR e `scripts/fabrica/laco.py` escolhe um passo:

| Como está o commit atual | Passo |
| --- | --- |
| checks rodando, ou outro agente com a PR | espera |
| `Freios` ou `Auditoria de dependências` vermelho, ou a revisão pediu mudanças | `agent:implement`: `agent-implement-pr.yml` recebe os achados e o log |
| sem revisão deste commit | `agent:review`: a revisão lê só a diferença desde a anterior |
| aprovado, com prova concluída, sem veto e com todos os checks exigidos e extras verdes ou extras pulados | merge automático do GitHub, preso a este commit |
| conflito que o atualizador pode atender e `FABRICA_ATUALIZA=tudo` | aguarda sem marcar revisão manual, mesmo com CLEAN no head antigo |
| quarta volta, demais conflitos, veto à mescla, porta sem volta ou arquivo da própria Fábrica | `needs-a-human`, com motivo e próxima ação |

- Quem grava o Registro é o job `publish` da revisão, com os dados do parecer, nunca o agente. Revisão que fez commit não aprova: a seguinte lê o que ela mudou.
- Commit novo desfaz o merge automático já marcado, e o Registro antigo não vale para ele. Quando o atualizador troca um head CLEAN por uma resolução de conflito, pede revisão no SHA publicado. Se o pedido falhar após as tentativas, o publicador sinaliza a parada na PR sem marcar outro head.
- Se o implementador não escrever as linhas "Atenção" ou "Categoria", o job `publish` completa com `MÉDIA` e `recurso`; se o corpo mencionar atenção ou ALTA em qualquer lugar e o Registro não conseguir ler o valor, a Atenção não é preenchida e a PR espera uma pessoa. Arquivo sensível continua exigindo ALTA e uma pessoa.
- Para tirar uma PR do laço, retire `agent:loop`. Com agentes e revisão ligados, o workflow relê a PR e desarma o merge pendente se ela ainda estiver fora do laço. Confira o desarme no GitHub.
- Para parar, desligue primeiro `FABRICA_MERGE`. A cada decisão o laço desarma merges pendentes se essa chave estiver desligada ou a PR estiver bloqueada. Antes de desligar a revisão ou os agentes, confira as PRs abertas e cancele qualquer agendamento restante com `gh pr merge N --disable-auto`: mudar uma variável não gera evento.
- `agent:blocked` indica falha de execução. Com `needs-a-human`, o chief cuida da revisão manual ou do conserto; produto, custo, publicação, mudanças irreversíveis e autorização de merge são do dono.
- A implementação não começa de novo se a issue tiver execução ativa marcada ou PR aberta da Fábrica, inclusive a alternativa do revisor. A marca órfã não impede uma nova tentativa. A entrega usa `Refs`; só `Entrega: integral <SHA completo do commit entregue>` permite `Closes`.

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

## Encaminhamento (em observação, nada usa ainda)

`scripts/fabrica/encaminhar.py` separa cada caso em `nada`, `esperar`, `recuperar`, `chief` ou `dono`. Não chama modelo, não envia e não grava. Quem chama entrega os fatos já conferidos (o módulo não lê texto livre) e guarda as chaves já vistas para `varrer`.

- Sem caso, versão, evidência ou motivo da lista: `nada`. Dependência aberta: `esperar`, sem perguntar.
- Acesso, gasto novo, publicação e irreversível: `dono`.
- `recuperar` só revisa, corrige ou reexecuta, com autorização registrada, sem execução ativa e dentro do teto de voltas. Reexecutar o Registro exige `CLEAN`; parecer que não é `CLEAN` nem `FINDINGS` não vale como conserto.
- A chave muda quando a saída, o motivo, a versão, a evidência ou `voltas` muda; quem chama soma uma volta a cada tentativa.
- Falha herdada esperando a causa, e escolha do dono, agrupam por `raiz` e `assinatura` sem olhar a evidência de cada caso: quem chama muda a `assinatura` quando a evidência comum muda.
- Não há conferência de consertos aqui: commit novo sem parecer pede `revisar`. A regra de que só o chief confere o conserto fica para a integração, antes de ligar as ações.

## Seleção por dependência (em observação, nada usa ainda)

`scripts/fabrica/selecao.py` recebe os pedidos (`fila.Pedido`), o grafo de bloqueios e se ainda cabe uma execução, e devolve as issues liberadas e as retidas com o motivo. Não chama modelo, não envia e não grava.

- O grafo é `{numero: bloqueios}`, com os dicionários de `dependencies/blocked_by`. Issue sem entrada, com `None` ou com bloqueio sem número ou estado fica retida.
- Só libera bloqueador fechado como `completed`. Aberto (mesmo reaberto), `not_planned`, `duplicate` e ciclo retêm. Dependência não é pergunta ao dono.
- Ticket com etiqueta `wayfinder:` só sai se o número estiver em `prontos`: quem chama diz que o mapa está pronto.
- Com `agent:in-progress` não sai de novo, e pedido repetido conta uma vez. O teto é por execução: sem vaga, nada sai.
- Não guarda estado: quem chama recalcula com fatos novos quando um bloqueador fecha e antes de agir.
- Ponto de consumo, preso em `test_selecao.py`: em `entrada.lote`, sobre as issues marcadas e antes de `ler_issue`, que vem antes da reserva e do modelo.
- Antes de ligar: acordar a retida quando o bloqueador fecha, revalidar antes de reservar e de aplicar o plano, lote todo retido sem gastar execução, revisão independente e teste em sombra.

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
