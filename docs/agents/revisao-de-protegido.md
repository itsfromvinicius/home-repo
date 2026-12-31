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

Travas do CLEAN, todas no mesmo SHA. A revisão não roda mutação (decisão do dono em 31/12): o worker ou o chief continuam pedindo à parte, e a falta dela não bloqueia.

- **Segunda revisão.** Com arquivo de `DA_FABRICA`, o laço pede outra `agent:review` e só conta dois CLEAN de revisores distintos. As demais PRs continuam com uma.
- **Sim do dono.** PR que muda uma trava da Fábrica (a lista `SEMPRE` de `nivel.py`, `travas.py` ou `rigor.py`, pelo nome novo ou antigo) só mescla com `Sim do dono` literal na revisão CLEAN deste SHA, junto de `Exige pessoa: sim`; sem ele, o chief pergunta ao dono. `scripts/mutar/equivalentes.json` não conta. O classificador inteiro da #1321 não é aplicado aqui.
- **Prova** dos arquivos graves, checks verdes e os vetos de sempre.
- **Fluxo proposto.** PR que altera `.github/workflows/` ou `.github/actions/` não mescla sozinha: os checks dela rodaram com o próprio fluxo proposto.

`agent:blocked` fica para falha de execução (`passo.destino_da_falha`), decisão de pessoa, prova grave faltando, veredito que não vale como achado e teto de tentativas. O comentário diz o motivo e quem age.

- Instruções, skills, `.claude/` e `.mcp.json` são copiados da principal por `abrir_revisao.sh`, mesmo quando a proposta os apaga. Links novos viram texto.
- `.sandcastle/.env` não chega ao Claude: cada chamada para se ele for arquivo e repassa só as variáveis do agente (`without-env-file.ts`). Para ler a versão proposta, use `git show HEAD:<caminho>`.

**Limite.** O evento `pull_request` executa o YAML proposto. Alterar `agent-review.yml` permite, portanto, executar outro fluxo com acesso às chaves do repositório. Qualquer colaborador com escrita já tinha esse alcance: a recusa anterior ficava no mesmo YAML e não o limitava. Pendência: iniciar por `workflow_run` e restringir as chaves à principal.
