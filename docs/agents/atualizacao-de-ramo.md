# Atualização de ramo (`agent:update-branch`)

1. O que não se cruza é juntado pelo git, sem LLM.
2. Lista em que os dois lados só acrescentaram itens é juntada por script (`scripts/fabrica/juntar_listas.py`), sem LLM. Vale para item de uma linha; ficam de fora `docs/`, a regra e a configuração dos agentes (`AGENTS.md`, skills, `.sandcastle/`, `.pi/`) e, como antes, `.claude/` e `.github/`, porque ali duas linhas novas podem ser regras opostas. Valor solto que os dois lados acrescentaram em código também vai ao Opus: pode ser o mesmo item ou dois.
3. O resto vai ao Opus. Regras opostas: ele escolhe e explica quando é técnico; quando é de produto, não junta, pergunta e a PR vai a `needs-a-human`. O chief escreve a resposta do dono na descrição da PR, que é o que o agente lê, e retira a etiqueta: a atualização tenta de novo, mesmo sem a `main` andar.

## O que o atualizador pode escrever

Regra do dono (02/01/2027): quem junta a main pode mudar, criar, mover ou apagar qualquer arquivo versionado que a junção exigir, inclusive `.github/`, `scripts/freios/` e as instruções dos agentes. Ficam fora `.git/`, segredos e o que está fora do repositório (`scripts/fabrica/atualiza_escrita.py`). A liberdade é de escrita, não de escopo: ele só reconcilia os dois lados.

A proteção fica na saída. O comentário da PR lista, por script, cada arquivo mudado fora do conflito e o motivo. Arquivo protegido que passa a mudar segue, na mescla, [quem dá o sim](revisao-de-protegido.md#quem-dá-o-sim), como em qualquer PR.

Antes de publicar, o job `prova`, sem segredo, roda os testes Python que alcançam os arquivos mexidos, pelo mapa de `scripts/mutar/ligados.py` (`scripts/fabrica/atualiza_prova.py`). O agente já os roda e conserta na mesma execução o que a junção quebrou; teste que ainda falhar segura a publicação.

## Depois de juntar

- Commit anterior com CLEAN: o CLEAN continua valendo, sem review, quando a mudança da PR só trocou de lugar, mesmo em arquivo fora do conflito; só os checks decidem. PR que ainda não tinha CLEAN segue para a primeira revisão dela.
- Código novo (linha que nem a PR nem a main traziam) precisa de teste que falhe sem ele e passe com ele. Sem isso, vai para revisão se a PR teve menos de duas; com duas, pergunta ao dono (`needs-a-human`). Nunca há terceira. Se sumiu parte da mudança da PR que a main também não trazia, vale a mesma regra, mesmo com teste. Código novo em arquivo que estava em conflito não dá para provar por script e segue a mesma regra.
- O que pede o `Sim do dono` ([quem dá o sim](revisao-de-protegido.md#quem-dá-o-sim)) continua pedindo no commit novo.
- Check de código reprovado vai a `agent:implement`, mesmo com `FABRICA_DESTRAVA` desligada. O `Sim do dono` pendente não segura o conserto: ele volta a ser pedido na mescla.
- Conserto de parecer sem achado sempre pede revisão: o código novo ninguém leu. Exceção: o pedido de prova, que só publica arquivo de teste e libera com o teste medido (`scripts/fabrica/prova_pedida.py`).

## Quando não junta

Com `FABRICA_DESTRAVA=ligada`, a PR fica em `agent:in-progress` com recibo e o [diagnóstico](diagnostico-de-falha.md) lê a execução (`scripts/fabrica/atualiza_falha.py`); `agent:blocked` vem do resultado dele ou do prazo. Sem a variável, ou em PR que já é um conserto da Fábrica, vai direto a `agent:blocked`.
