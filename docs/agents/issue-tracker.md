# Issue tracker: GitHub

Os planos, specs e tickets do home-repo são issues no GitHub (o repo deste clone), mexidas com o `gh`. Nada disso mora em arquivo no repo: o que já foi feito fica no histórico do git, e o que falta fica numa issue.

## Convenções

- **Criar**: `gh issue create --title "..." --body-file <arquivo>` (o corpo num arquivo temporário, apagado depois).
- **Ler**: `gh issue view <n> --comments`.
- **Listar**: `gh issue list --state open --json number,title,labels,assignees` com `--label` e `--state`.
- **Comentar**: `gh issue comment <n> --body "..."`.
- **Rótulos**: `gh issue edit <n> --add-label "..."` / `--remove-label "..."`.
- **Fechar**: `gh issue close <n> --comment "..."`.

O GitHub usa a mesma numeração para issues e PRs: um `#42` solto pode ser qualquer um dos dois (`gh pr view 42`, e se falhar `gh issue view 42`).

## Quando um skill diz "publique no issue tracker"

Crie uma issue no GitHub.

## Quando um skill diz "busque o ticket"

Rode `gh issue view <n> --comments`.

## Pedido que depende de outra PR

Antes de pedir `agent:implement`, confira se o código de que o pedido depende já está na main. Se está numa PR aberta, registre no corpo da issue, numa linha própria: `Depende da PR: #N` (várias: `#N, #M`). A Fábrica só implementa depois que todas entram; com a fila ligada o pedido espera e volta sozinho, sem ela é recusado e a etiqueta sai. Uma PR fechada sem entrar segura o pedido até a linha ser corrigida. A dependência nativa do GitHub só liga issues.

## Operações do wayfinder (Wayfinding operations)

Usadas pelo skill `wayfinder`. O **mapa** é uma issue só, com as **issues filhas** como tickets.

- **Mapa**: issue com o rótulo `wayfinder:map`, com Destination, Notes, Decisions so far, Not yet specified e Out of scope no corpo.
- **Ticket**: issue filha ligada ao mapa como sub-issue do GitHub (`gh api --method POST repos/{owner}/{repo}/issues/<mapa>/sub_issues -F sub_issue_id=<id do ticket>`), com o rótulo `wayfinder:<tipo>` (`research`, `prototype`, `grilling` ou `task`) e `Pai: #<mapa>` no topo do corpo.
- **Bloqueio**: a dependência nativa do GitHub, `gh api --method POST repos/{owner}/{repo}/issues/<ticket>/dependencies/blocked_by -F issue_id=<id do bloqueador>`. O `id` é o número do banco (`gh api repos/{owner}/{repo}/issues/<n> --jq .id`), não o `#número` nem o `node_id`. O corpo repete a lista em "Bloqueado por", para quem lê.
- **Fronteira**: as filhas abertas do mapa (`gh api repos/{owner}/{repo}/issues/<mapa>/sub_issues`), sem bloqueador aberto (`issue_dependencies_summary.blocked_by` igual a 0) e sem responsável; vale a primeira na ordem do mapa.
- **Pegar**: `gh issue edit <n> --add-assignee @me`, a primeira escrita da sessão.
- **Resolver**: `gh issue comment <n> --body "<resposta>"`, `gh issue close <n>` e uma linha com o resumo e o link em Decisions so far do mapa.

## Rótulos da triagem

Usados pelo skill `triage` (`.agents/skills/triage/SKILL.md`). Os nomes do repo são os canônicos:

- Categoria: `bug`, `enhancement`.
- Estado: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`.

PR não leva rótulo de estado: o estado dela sai dos checks e dos Workers a cada volta (`python -m scripts.crew_triagem`).

## Etiquetas dos agentes

Só funcionam com a Fábrica ligada (`docs/fabrica.md`). As três primeiras começam trabalho e gastam cota na hora.

| Etiqueta | O que dispara |
|---|---|
| `agent:implement` | um agente implementa a issue e abre a PR em rascunho |
| `agent:review` | outro agente revisa a PR |
| `agent:explore` | um agente lê as issues com ela e separa o que é fácil do que precisa de decisão |
| `agent:spec` | gera uma spec a partir de um mapa concluído ([regras](spec-do-mapa.md)) |
| `agent:implement-spec` | [Divide a spec ou a issue comum confirmada](divisao-da-spec.md) em tarefas sem iniciar construção. A spec nunca leva `agent:implement`. |
| `agent:in-progress` | nada; um agente está trabalhando |
| `agent:queued` | nada ainda; espera a vez |
| `agent:blocked` | nada; a execução falhou, e o comentário diz como repetir |
| `agent:update-branch` | o atualizador junta a principal ao ramo e resolve o conflito; se não conseguir, vira `agent:blocked` com o motivo |
| `needs-a-human` | nada; espera uma decisão de gente |

A PR leva uma etiqueta de estado só: pôr a nova retira a anterior. `needs-a-human` não conta como estado do robô.

Enquanto a PR está em `agent:in-progress` e a execução ainda roda, o `crew.py` não a tira do rascunho, não abre worker de conserto para ela nem deixa o vigia empurrar ou etiquetar. Emergência: `--mesmo-em-execucao "motivo"` em `spawn` ou `mesclar`, que fica nos eventos como `pr_em_execucao_forcada`. `crew.py sim` continua livre. Push direto por git não é coberto.

`ready-for-agent`, da triagem, não começa agente neste repositório.

## Medir a suíte

No `implement` e no `implement-pr`, `scripts/fabrica/espera_de_comando.py` recusa antes de começar um comando com muitos módulos de teste ou `sleep` longo; dentro de um laço, cada `sleep` conta dez vezes. Os limites ficam nesse arquivo.

Issue cuja tarefa é medir os testes libera os dois com esta linha sozinha, no pedido:

```
Medir a suíte: sim
```
