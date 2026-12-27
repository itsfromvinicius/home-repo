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

A consulta anônima do vigia tem intervalo de cinco minutos. Primeiro ela busca exclusivamente eventos da issue 476. Só uma nova aplicação de `agent:ler` pelo dono dentro da janela autoriza a consulta da issue. O GitHub devolve texto e etiquetas juntos. Outra etiqueta de agente impede o processamento, não o download. O vigia reconfere o evento e anota localmente identificador, SHA-256 e quantidade de critérios. Nenhum modelo participa. O GitHub só recebe consultas.

Sem o marco privado em `_ler-476`, o leitor fica inativo. O marco exige início e fim absolutos. Ao expirar a janela ou reservar o único evento, o leitor cria um recibo terminal exclusivo antes de qualquer consulta do corpo. Não há nova consulta nas rodadas seguintes, nem depois de reiniciar o vigia. Uma interrupção após reservar exige conferência manual. Histórico paginado impede a leitura.

Vêm dos workflows do dono. Nascem desligados: sem a variável `FABRICA_AGENTES` igual a `ligada`, nada roda.

| Etiqueta | O que dispara | O que sai |
|---|---|---|
| `agent:explore` na issue | `agent-explore.yml` lê todas as issues abertas com ela | comentário em cada uma, e depois `agent:implement` (fácil), `needs-a-human` (precisa de decisão) ou fechada (repetida) |
| `agent:implement` na issue | `agent-implement.yml` | PR em rascunho, já com `agent:review` |
| `agent:review` na PR | `agent-review.yml`, outra execução | parecer, comentários nas linhas e a PR fora de rascunho |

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
