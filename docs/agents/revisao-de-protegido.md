# Revisão de PR com arquivo protegido

A revisão aceita qualquer arquivo. `dos_arquivos`, em `scripts/fabrica/porteiro.py`, só decide se o revisor pode corrigir. São protegidos: tudo fora de `scripts/` e `docs/`, instruções, freios, mutação, `docs/agents/` (salvo imagem) e link simbólico novo. Lista ilegível conta como protegida.

- Em arquivo protegido o revisor lê, testa e escreve o parecer. O job que publica recusa a entrega se vier commit.
- Publicado o parecer, a PR segue no laço (`passo.py`), sem `agent:blocked`.

## Caminho rigoroso

Vale para arquivo protegido e para `DA_FABRICA` (`.github/`, `.sandcastle/`, `scripts/fabrica/` e o restante da lista em `porteiro.py`). O código é `scripts/fabrica/travas.py` e `rigor.py`, sempre o da principal.

| Parecer do commit atual | O que o laço faz |
|---|---|
| Exige pessoa: sim ou dúvida, sem `Sim do dono` | `agent:blocked` com o motivo; quem age é o chief |
| FINDINGS fora de `DA_FABRICA` | pede `agent:implement`; o commit novo volta para `agent:review` |
| FINDINGS com arquivo de `DA_FABRICA` | o robô não conserta; comentário ao chief. O ponto de decisão é `travas.sem_robo` (#1321) |
| CLEAN | mescla se todas as travas abaixo passarem |

Travas do CLEAN. Valem para o head atual; só o primeiro dos dois pareceres da segunda revisão pode ser de um head anterior. A revisão não roda mutação (decisão do dono em 31/12): o worker ou o chief continuam pedindo à parte, e a falta dela não bloqueia.

- **Segunda revisão.** PR com arquivo de `DA_FABRICA` só mescla com pareceres de dois revisores independentes, somados os heads anteriores, e CLEAN no último deles, dado sobre a ponta. Ficam fora da conta chief, autor, `agent-implement` e o registro que leva a linha `Sim do dono` (`rigor.independente`, também usado pelo Crew). São duas rodadas por PR no máximo, e achado na segunda vai ao chief. As demais PRs continuam com uma.
- **Sim do dono.** Alterar os arquivos que seguram a própria mescla (`SEMPRE` em `nivel.py`, mais `travas.py`, `rigor.py`, `passo.py`, `entrada.py` e `laco.py`, onde ficam as decisões sobre checks e pergunta a pessoa; renomeação vale pelos dois nomes) exige a autorização escrita do dono: revisão CLEAN da ponta com `Exige pessoa: sim` e a linha `Sim do dono`. Enquanto ela falta, o chief leva a pergunta a quem é dono. A lista de casos aceitos pela mutação (`scripts/mutar/equivalentes.json` e os `.json` diretos de `scripts/mutar/equivalentes/`) fica de fora, assim como o restante do classificador da #1321. Outro arquivo, subpasta ou extensão de `scripts/mutar/` segue na trava.
- **Prova** dos arquivos graves, checks verdes e os vetos de sempre.
- **Link simbólico.** PR que traz link simbólico não mescla sozinha, mesmo com o nome comum: o laço consulta o modo na árvore do head e chama o chief.
- **Fluxo proposto.** PR que altera `.github/workflows/` ou `.github/actions/` não mescla sozinha: os checks dela rodaram com o próprio fluxo proposto. O aviso ao chief diz quando ainda falta o sim do dono.

`agent:blocked` fica para falha de execução (`passo.destino_da_falha`), decisão de pessoa, prova grave faltando, veredito que não vale como achado e teto de tentativas. O comentário diz o motivo e quem age.

- Instruções, skills, `.claude/` e `.mcp.json` são copiados da principal por `abrir_revisao.sh`, mesmo quando a proposta os apaga. Links novos viram texto.
- `.sandcastle/.env` não chega ao Claude: cada chamada para se ele for arquivo e repassa só as variáveis do agente (`without-env-file.ts`). Para ler a versão proposta, use `git show HEAD:<caminho>`.

**Limite.** O evento `pull_request` executa o YAML proposto. Alterar `agent-review.yml` permite, portanto, executar outro fluxo com acesso às chaves do repositório. Qualquer colaborador com escrita já tinha esse alcance: a recusa anterior ficava no mesmo YAML e não o limitava. Pendência: iniciar por `workflow_run` e restringir as chaves à principal.
