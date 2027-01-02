# As chaves da Fábrica fora do alcance dos ramos

A Fábrica usa `FACTORY_PAT` e `CLAUDE_CODE_OAUTH_TOKEN`. Com elas num environment que só aceita a `main`, um workflow alterado num ramo não as recebe antes de a PR ser mesclada. Só então os robôs podem entregar mudança em `.github/workflows/` e `.github/actions/`.

## O que muda quando liga

A variável `FABRICA_AMBIENTE` guarda o nome do environment. Vazia, tudo funciona como antes.

| | Vazia | Preenchida |
|---|---|---|
| Quem começa review e implement-pr | a etiqueta, no evento da PR | `agent-loop.yml`, que dispara o workflow da `main` |
| YAML usado | o do ramo | o da `main` |
| Chaves | do repositório | do environment |
| Pasta de workflows | fechada | aberta se as três condições abaixo valerem |

A pasta abre quando o environment existe, aceita só o ramo `main` e as chaves não existem mais no repositório. `agent-chaves.yml` confere a cada execução, sem mostrar valor. Na dúvida, fica fechada e a entrega vai ao chief.

Mesmo aberta, continua recusado o workflow que roda num ramo e pede permissão de escrita, ou que o leitor não entenda: ele agiria antes do sim do dono. No implement, no implement-pr e na review, a entrega fica guardada e vira pergunta ao dono na issue ou na PR; `python3 scripts/crew.py sim <número> "<fala>"` publica esse mesmo commit enquanto o artefato `delivery` existir.

## Como a PR chega à main

`agent-sino.yml` roda no evento da PR, sem permissão e sem chave, e só avisa. `agent-loop.yml` ouve o aviso na `main`, relê a PR pela API e dispara review ou implement-pr. O workflow disparado confere de novo PR aberta, etiqueta, autor, origem e commit antes de tocar nas chaves. Se o disparo falhar, a etiqueta fica e a varredura de 10 em 10 minutos tenta outra vez.

## Ligar

Crie chaves novas; não use "Regenerate" nem apague as atuais antes do passo 5. Os passos 2 e 3 podem ser adiantados; o 4 exige os três primeiros.

1. **Mesclar** a mudança que trouxe esta página. Conferir: `agent-sino.yml` está na `main`.
2. **Criar o environment** (dono), em Settings → Environments: nome `fabrica`; em "Deployment branches and tags", "Selected branches and tags" com uma regra de Branch, `main`. Sem "Required reviewers" nem "Wait timer". Conferir: a tela mostra uma regra só.
3. **Colar as duas chaves** (dono) em **Environment secrets** desse environment, com os mesmos nomes. Conferir: `gh secret list --env fabrica` mostra os dois nomes.
4. **Ligar:** `gh variable set FABRICA_AMBIENTE --body fabrica`. Conferir: ponha `agent:review` numa PR pequena; a revisão aparece no ramo `main`, por `workflow_dispatch`, e publica o parecer. Se não, volte atrás.
5. **Apagar as chaves do repositório**, depois de acabarem as execuções antigas: `gh secret delete FACTORY_PAT` e `gh secret delete CLAUDE_CODE_OAUTH_TOKEN`. Conferir: `gh secret list` não mostra nenhuma das duas.
6. **Provar:** peça `agent:implement` numa issue que mude um workflow. O log de `chaves` diz "Fluxos abertos aos robôs" ou o que falta. A PR só para em `needs-a-human` nos casos de [quem dá o sim](agents/revisao-de-protegido.md#quem-dá-o-sim).

## Permissão do FACTORY_PAT

O GitHub só aceita push que muda workflow se o token tiver a permissão. Em https://github.com/settings/tokens, abra o token: a tela mostra as permissões, nunca o valor.

- Fine-grained: Repository permissions → **Workflows** em "Read and write".
- Classic: a caixa **workflow** marcada.

Sem ela, o push falha e a tarefa para no chief; nada é publicado pela metade.

## Voltar atrás

1. Se o passo 5 já foi feito, o dono cola de novo as duas chaves em **Repository secrets**.
2. `gh variable delete FABRICA_AMBIENTE`.

A pasta fecha e a Fábrica volta ao gatilho antigo. O environment pode ficar: sem a variável, ninguém o usa.
