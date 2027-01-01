# Quais skills e guias do home-repo servem ao PerpetualMiner?

Ticket: https://github.com/itsfromvinicius/home-repo/issues/1566

Commits comparados:
- home-repo [`07a74c7b`](https://github.com/itsfromvinicius/home-repo/tree/07a74c7b5261df199a41b3da43d92b8af992d7c0)
- PerpetualMiner [`7520e0d7`](https://github.com/itsfromvinicius/PerpetualMiner/tree/7520e0d7198dbe9a7c9a868a6d0bd180c8309291)

Método: leitura e `diff` dos arquivos. Nenhum teste do PerpetualMiner foi rodado.

## O que guardar antes da troca

Sugestão: um guia novo no PerpetualMiner, `docs/agents/skills.md`, apontado pelo `AGENTS.md` de lá. O nome é só proposta. Ele guardaria:

- **Revisão sem outros agentes.** Fazer os dois eixos em duas passadas seguidas, cada uma escrita num arquivo antes da outra, e dizer no registro que foi o mesmo revisor.
- **Registro da revisão.** Usar `node scripts/ci/registrar-na-pr.js revisao`, com `--pr`, `--head`, `--autor`, `--revisor` e `--risco`.
- **O que barra o merge.** Vale o [`CODING_STANDARDS.md`](https://github.com/itsfromvinicius/PerpetualMiner/blob/7520e0d7198dbe9a7c9a868a6d0bd180c8309291/CODING_STANDARDS.md): ALTA ou regressão barra; MÉDIA nova se conserta se for barato; o resto vira issue. A skill daqui usa repetição × perigo.
- **Glossário.** Onde a skill diz `GLOSSARY.md`, usar `glossary.md`. Sem isso, um agente pode criar um segundo glossário, fora da regra que confere o primeiro. O lugar é [`docs/agents/domain.md`](https://github.com/itsfromvinicius/PerpetualMiner/blob/7520e0d7198dbe9a7c9a868a6d0bd180c8309291/docs/agents/domain.md), que hoje só traduz `CONTEXT.md`.
- **ADR antigo.** Dizer se ele é apagado ou mantido (ver `domain-modeling` na tabela).

## As 14 skills de mesmo nome

Quase todas também ganham um `agents/openai.yaml`, que não muda o texto da skill.

| Skill | Diferença real na versão do home-repo | Só serve ao PerpetualMiner | Para onde vai |
|---|---|---|---|
| `code-review` | Inclui arquivos não rastreados, limita a amostra a 15 min, dá nota aos achados e usa o registrador em Python. Só roda quando chamada | Duas passadas quando não pode abrir agentes | Guia novo, com o comando Node e a regra de merge |
| `codebase-design` | `GLOSSARY.md`. Só roda quando chamada | Nome do glossário | `docs/agents/domain.md` |
| `diagnosing-bugs` | Explica melhor o roteiro com humano e manda provar que a mutação entrou | Nome do glossário | `docs/agents/domain.md` |
| `domain-modeling` | `GLOSSARY.md` e `GLOSSARY-MAP.md`, regra para nomes genéricos, e manda apagar o ADR substituído | Nome do glossário; campo Status do ADR | `docs/agents/domain.md` |
| `grill-with-docs` | Rodadas em página lavish | Nada | Não precisa |
| `grilling` | Rodadas em página lavish, com `LAVISH.md`; "sim" aceita a recomendação | Nada | Não precisa; levar `lavish` junto |
| `implement` | Cita `tdd` e `code-review` por caminho | Nada | Não precisa; os caminhos têm de existir |
| `prototype` | Resumos mais curtos | Nada | Não precisa |
| `research` | Pede contexto novo para o agente | Nada | Não precisa |
| `tdd` | `GLOSSARY.md`, cita `codebase-design` por caminho. Só roda quando chamada | Nome do glossário | `docs/agents/domain.md` |
| `to-spec` | Nenhuma no `SKILL.md` | Nada | Não precisa |
| `to-tickets` | Cada ticket vira sub-issue da issue de origem | Nada | O guia de issues de lá já descreve sub-issues |
| `triage` | Reescrita em português, com foco em PRs paradas de todos os repos; sai `OUT-OF-SCOPE.md` | PRs de fora não contam como pedido | Já está em `docs/agents/issue-tracker.md`, mas a skill nova não lê essa opção |
| `wayfinder` | Página lavish, etiquetas só do mapa, pesquisa em ramo sem PR, leitura do tipo pela etiqueta | Nada | Não precisa |

A pasta `.out-of-scope/`, usada pela `triage` antiga, não existe no PerpetualMiner. Nenhum registro se perde.

### Efeitos colaterais

- `code-review`, `codebase-design` e `tdd` passam a ter `disable-model-invocation: true`.
- A skill `improve-codebase-architecture`, que só existe lá, chama `codebase-design` pela ferramenta Skill. Com a trava, essa chamada deve falhar; ela teria de citar o arquivo por caminho.
- A skill `delete-comment`, também só de lá, cita `.claude/skills/domain-modeling/ADR-FORMAT.md`. Esse caminho precisa continuar válido.
- Apagar ADRs pode quebrar links. O PerpetualMiner tem a regra `link-de-doc`, que confere isso.

## Skills que só existem no home-repo

| Skill | Serve lá? | Motivo ou ajuste |
|---|---|---|
| `pr` | Sim | O modelo de PR de lá já cita `/pr`. Manter as linhas `Atenção:` e `Política:` |
| `lavish` | Sim | `grilling`, `grill-with-docs` e `wayfinder` passam a depender dela |
| `handoff` | Sim | Não depende do repo |
| `unslop` | Sim, com ajuste | `roteiro-falado.md` é dos vídeos e cita arquivos daqui |
| `implement-spec` | Sim, com ajuste | Manda ler a `tdd` "in the Home Repo" |
| `writing-for-agents` | Sim, com ajuste | Parte do texto fala das pastas das máquinas do Time |
| `retro` | Sim, com ajuste | Procura `writing-for-agents` em `~/.agents/skills/` |
| `mutation-testing` | Ainda não | `scripts.mutar` não existe lá |
| `triagem-de-pedido` | Só daqui | A rota alimenta o `crew.py spawn` |
| `chief-of-staff` | Só daqui | É o trabalho do Chief |
| `aapanel`, `buy-domain` | Só daqui | Servidores, domínios e compras |
| `garimpo`, `video`, `verify-video` | Só daqui | Produção de vídeo |
| `verify-home` | Só daqui | Telas do home-repo; lá existe `verify-perpetualminer` |

## Citados aqui e ausentes lá

| Citado | Quem cita | O que fazer |
|---|---|---|
| `python -m scripts.freios.registrar_na_pr` | `code-review` | Usar o registrador Node |
| `python -m scripts.crew_triagem`, `scripts/crew.py`, `repos.json` | `triage` e seu `AGENT-BRIEF.md` | Rodar a volta das PRs só no home-repo |
| `wiki/index.md` | `triage` | Idem |
| `.agents/skills/tdd`, `code-review`, `codebase-design` | `implement`, `implement-spec`, `tdd` | Instalar em `.agents/skills/` e ligar em `.claude/skills/` |
| `.agents/skills/grill-with-docs`, `grilling/LAVISH.md`, `lavish` | `triage`, `grill-with-docs`, `wayfinder`, `grilling` | Idem |
| `GLOSSARY.md`, `GLOSSARY-MAP.md` | `codebase-design`, `diagnosing-bugs`, `domain-modeling`, `tdd`, `pr` | Traduzir em `docs/agents/domain.md` |
| `python -m scripts.mutar` | `mutation-testing` | Não levar por enquanto |
| `scripts/pessoal.py`, `docs/video/` | `unslop/roteiro-falado.md` | Não levar esse arquivo |
| `state/crew/`, `.pi/`, `docs/agents/entrega-do-dono.md` | `chief-of-staff`, `triagem-de-pedido` | São só daqui |

`CONTRIBUTING.md` também não existe lá, mas a `code-review` só o usa se existir. `/setup-matt-pocock-skills` é o caso inverso: cinco skills daqui a citam, e ela só existe no PerpetualMiner.

O PerpetualMiner já liga 11 skills próprias de `.claude/skills/` para `.agents/skills/`. O mesmo arranjo resolve os caminhos acima.

## Arquivos sensíveis do PerpetualMiner

Há duas listas fixas no home-repo: [`CAMINHOS_SENSIVEIS`](https://github.com/itsfromvinicius/home-repo/blob/07a74c7b5261df199a41b3da43d92b8af992d7c0/scripts/freios/registro_da_pr.py), que eleva a atenção da PR, e [`PROTEGIDOS`](https://github.com/itsfromvinicius/home-repo/blob/07a74c7b5261df199a41b3da43d92b8af992d7c0/scripts/fabrica/agente.py), que limita o agente.

O PerpetualMiner já tem a [própria lista](https://github.com/itsfromvinicius/PerpetualMiner/blob/7520e0d7198dbe9a7c9a868a6d0bd180c8309291/scripts/ci/caminhos-sensiveis.js). Hoje a Fábrica só roda lá os freios e a auditoria de dependências.

**Já na lista de lá, a manter**
- `.github/`, `scripts/regras/`, `scripts/ci/`, `scripts/ganchos/`, `.claude/`, `.agents/`
- `AGENTS.md` e `CLAUDE.md`, em qualquer pasta

**Publicação, a acrescentar**
- `conexao/`, `relato/worker/`, `scripts/site/`, `preview/site/`, `docs/loja/`, `docs/ankiweb/`
- `scripts/arquivos-do-pacote.js`, `scripts/empacotar-extensao.mjs`, `scripts/empurrar-a-versao.js`
- `complemento/`: `empacotar.py`, `versao_no_merge.py`, `versoes.json`, `versoes-reservadas.json`, `manifest.json`, `atualizacao.py`, `atualizacao_do_anki.py`
- `firebase.json`, `.firebaserc`, `vercel.json`

**Permissões, a acrescentar**
- `manifest.json`: permissões, sites e scripts de conteúdo
- `docs/loja/permissoes.md` e `docs/loja/praticas-de-privacidade.md`, já cobertos por `docs/loja/`

**Login e chaves, a acrescentar**
- `lib/`: `entrada-com-google.js`, `chave-da-openai.js`, `chave-legada.js`, `conferencia-da-chave-do-gemini.js`, `pareamento.js`
- `painel/`: `painel-conta.js`, `painel-chave.js`, `painel-ia.js`, `painel-ia-chatgpt.js`
- `complemento/`: `login_do_chatgpt.py`, `chatgpt_oficial.py`, `rotas_do_chatgpt.py`, `chaves.py`, `nuvem_da_chave.py`, `rotas_da_chave.py`, `pareamento.py`, `rotas_do_pareamento.py`, `servidor.py`

**Pagamento e gasto, a acrescentar**

A busca por Stripe, Paddle, PayPal, Mercado Pago e Lemon Squeezy não achou cobrança no produto. O dinheiro em jogo é o gasto de quem usa com a IA.
- `complemento/`: `teto_do_mes.py`, `rotas_do_teto.py`, `limite_do_plano.py`, `custos.py`, `custos_dos_termos.py`, `envios_dos_custos.py`, `ia_dos_cartoes.py`, `ia_do_envio.py`, `openai_api.py`, `voz_da_openai.py`
- `engine/`: `cost_tracker.py`, `precos.json`, `provedores.py`, `openai_http.py`, `config.json`
- `painel/painel-teto.js`

**Dados, a acrescentar**
- `docs/seguranca/`: as regras do Firestore (`firestore.rules`) vão ao ar no push para a `main`
- `relato/contrato/`
- `lib/`: `sincronizacao.js`, `nuvem-do-firestore.js`, `historico.js`, `apagar-frases-pendente.js`, `configuracao.js`, `ranking.js`, `relato-filtro.js`, `relato-montagem.js`, `relato-envio.js`, `relato-captura.js`
- `painel/`: `painel-perigo.js`, `painel-frases-nuvem.js`
- `complemento/`: `pasta_de_dados.py`, `retencao_dos_envios.py`, `gravacao_de_json.py`, `passagem.py`, `passagem_das_copias.py`, `nota_a_gravar.py`

### Limites da lista

- Nos arquivos de produto, a classificação vem dos nomes, das tabelas de `docs/arquivos/` e de buscas no código. Não li cada arquivo por inteiro.
- Estar fora da lista não quer dizer seguro: [`docs/publicacao.md`](https://github.com/itsfromvinicius/PerpetualMiner/blob/7520e0d7198dbe9a7c9a868a6d0bd180c8309291/docs/publicacao.md) mostra que quase tudo na `main` chega a quem usa.
- A lista não vê endereço externo novo em outro arquivo. O check `scripts/ci/politica-do-site.js` já cobre isso e deve continuar.
- No home-repo, `CLAUDE.md` só conta na raiz em `CAMINHOS_SENSIVEIS`. Essa regra deixaria passar `engine/CLAUDE.md`.

## Não provado

- Se o check do PerpetualMiner aceitaria um registro feito pelo registrador do home-repo.
- Se as skills daqui passam em todas as regras de documentação de lá.

## Termos vagos ou em conflito

- **Tarefa e ticket:** o glossário reserva "ticket" para a issue do repo; `to-tickets` e `wayfinder` seguem esse uso.
- **Dono, maintainer e user:** o glossário usa Dono; as skills em inglês variam.
- **Sensível, protegido e grave:** são três listas no home-repo, com efeitos diferentes, e nenhum dos termos está no glossário.
- **Projeto:** o mapa usa a palavra para o repositório; o glossário prefere Repo de trabalho.
