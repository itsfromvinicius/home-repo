# Revisão de PR com arquivo protegido

A revisão aceita qualquer arquivo. `dos_arquivos`, em `scripts/fabrica/porteiro.py`, só decide se o revisor pode corrigir. São protegidos: tudo fora de `scripts/` e `docs/`, instruções, freios, mutação, `docs/agents/` (salvo imagem) e link simbólico novo. Lista ilegível conta como protegida.

- Em arquivo protegido o revisor lê, testa e escreve o parecer. O job que publica recusa a entrega se vier commit.
- Publicado o parecer, a PR segue no laço (`passo.py`), sem `agent:blocked`.

## Caminho rigoroso

Vale para arquivo protegido e para `DA_FABRICA` (`.github/`, `.sandcastle/`, `scripts/fabrica/` e o restante da lista em `porteiro.py`). O código é `scripts/fabrica/travas.py` e `rigor.py`, sempre o da principal.

| Parecer do commit atual | O que o laço faz |
|---|---|
| FINDINGS com arquivo de `DA_FABRICA`, achado que o robô alcança | pede `agent:implement`, mesmo com `Exige pessoa: sim`; segue em "Liberação do conserto" |
| FINDINGS com arquivo de `DA_FABRICA`, achado que o robô não alcança | `agent:blocked` com o motivo; quem resolve é o chief (`travas.sem_robo`, #1321) |
| FINDINGS fora de `DA_FABRICA` | pede `agent:implement`; segue em "Liberação do conserto" |
| Exige pessoa: sim ou dúvida, sem `Sim do dono`, nos demais casos | `agent:blocked` com o motivo; quem age é o chief |
| CLEAN | mescla se todas as travas abaixo passarem |

`Exige pessoa` trava a mescla, não o conserto. Depois do conserto, o `sim` dito num commit anterior (e a `dúvida`, em PR da Fábrica) continua pedindo o `Sim do dono` no head final. Vão ao dono antes do conserto: `Door: one-way` e pergunta de produto.

Um só destes achados leva o parecer inteiro ao chief:

- arquivo de trava: `SEMPRE` de `nivel.py` e a lista `TRAVAS` de `rigor.py`;
- instrução de agente: `.claude/`, `.agents/skills/`, `AGENTS.md`, `CLAUDE.md` e `CODING_STANDARDS.md` em qualquer pasta;
- `scripts/fabrica/entrega.py`;
- segurança com detalhe reservado;
- registro ilegível.

### Liberação do conserto

Regra do dono, de 31/12. `conserto.py`, com código da principal, registra a liberação do commit novo e dispensa nova leitura do revisor quando:

- o commit publicado veio da própria execução do `agent-implement-pr` e ainda é o head;
- cada achado que segura a PR tem resposta `fechado`, com commit deste conserto e teste ou prova;
- achado de Perigo 4 traz teste que a Fábrica rodou nos dois commits: falhava antes, passa agora. Só mede `unittest` de `scripts/`.

Os checks obrigatórios continuam valendo no commit novo, e push de outra pessoa não herda a liberação.

- **Quando o revisor volta:** Perigo 5, recusa do robô ou resposta que falta. O motivo sai na PR, e a leitura se limita à diferença desde o commit revisado.
- **Quando para no chief:** Perigo 5 nessa volta, ou teto esgotado (duas revisões ou dois consertos publicados, ou três rodadas sem publicar).

**Só declarado pelo robô:** que o commit citado fecha mesmo um achado de Perigo até 3, e o resultado escrito em `Prova`.

Na entrega, `entrega.proibidos_no_conserto` (código da principal) recusa inteiro o conserto que altera trava ou outro arquivo de `rigor.fora_do_conserto`, e a PR recebe um comentário com os arquivos. `agent-implement` não conta como revisor.

Travas do CLEAN. Valem para o head atual. A revisão não roda mutação (decisão do dono em 31/12): o worker ou o chief continuam pedindo à parte, e a falta dela não bloqueia.

- **Revisão independente.** Em PR com arquivo de `DA_FABRICA` basta uma, CLEAN na ponta (decisão do dono em 31/12). Depois de FINDINGS vale a liberação do conserto ou, se ela faltar, uma revisão CLEAN na ponta de quem não apontou achado nessa PR. Ficam fora da conta chief, autor, `agent-implement` e o registro que leva a linha `Sim do dono` (`rigor.independente`, também usado pelo Crew).
- **Sim do dono.** Alterar os arquivos que seguram a própria mescla (a lista `TRAVAS` de `rigor.py`, que já inclui `SEMPRE` de `nivel.py`; renomeação vale pelos dois nomes) exige a autorização escrita do dono: revisão CLEAN da ponta com `Exige pessoa: sim` e a linha `Sim do dono`. Enquanto ela falta, o chief leva a pergunta a quem é dono. A lista de casos aceitos pela mutação (`scripts/mutar/equivalentes.json` e os `.json` diretos de `scripts/mutar/equivalentes/`) fica de fora, assim como o restante do classificador da #1321. Outro arquivo, subpasta ou extensão de `scripts/mutar/` segue na trava.
- **Prova** dos arquivos graves, checks verdes e os vetos de sempre. Vale qualquer um: revisão CLEAN da Fábrica (`scripts/freios/prova_da_fabrica.py`), seção "Prova real" ou registro manual.
  - **Conferido por código:** a execução citada é do `agent-review.yml`, desta PR, neste head e com base na principal; o job `publish` terminou bem; e o passo `Factory proof` rodou, o que só acontece com CLEAN e lista de provas.
  - **Só declarado no parecer:** execução dos comandos, resultados citados e suficiência das provas.
  - **Prova pendente:** se um robô pode produzir a prova antes do merge, vira achado e volta ao robô; se ela só existe depois do merge, exige o sim do dono.
  - PR que altera `.github/workflows/` ou `.github/actions/` não usa a marca: segue com prova no corpo.
- **Link simbólico.** PR que traz link simbólico não mescla sozinha, mesmo com o nome comum: o laço consulta o modo na árvore do head e chama o chief.
- **Fluxo proposto.** PR que altera `.github/workflows/` ou `.github/actions/` não mescla sozinha: os checks dela rodaram com o próprio fluxo proposto. O aviso ao chief diz quando ainda falta o sim do dono.

`agent:blocked` fica para falha de execução (`passo.destino_da_falha`), decisão de pessoa, prova que só cabe depois do merge, veredito que não vale como achado e teto de tentativas. O comentário diz o motivo e quem age.

- Instruções, skills, `.claude/` e `.mcp.json` são copiados da principal por `abrir_revisao.sh`, mesmo quando a proposta os apaga. Links novos viram texto.
- `.sandcastle/.env` não chega ao Claude: cada chamada para se ele for arquivo e repassa só as variáveis do agente (`without-env-file.ts`). Para ler a versão proposta, use `git show HEAD:<caminho>`.

**Limite.** O evento `pull_request` executa o YAML proposto. Alterar `agent-review.yml` permite, portanto, executar outro fluxo com acesso às chaves do repositório. Qualquer colaborador com escrita já tinha esse alcance: a recusa anterior ficava no mesmo YAML e não o limitava. Pendência: iniciar por `workflow_run` e restringir as chaves à principal.
