# Atualização de ramo (`agent:update-branch`)

1. O que não se cruza é juntado pelo git, sem LLM.
2. Lista em que os dois lados só acrescentaram itens é juntada por script (`scripts/fabrica/juntar_listas.py`), sem LLM. Vale para item de uma linha; ficam de fora `docs/`, a regra e a configuração dos agentes (`AGENTS.md`, skills, `.sandcastle/`, `.pi/`) e, como antes, `.claude/` e `.github/`, porque ali duas linhas novas podem ser regras opostas. Valor solto que os dois lados acrescentaram em código também vai ao Opus: pode ser o mesmo item ou dois.
3. O resto vai ao Opus. Regras opostas: ele escolhe e explica quando é técnico; quando é de produto, não junta, pergunta e a PR vai a `needs-a-human`. O chief escreve a resposta do dono na descrição da PR, que é o que o agente lê, e retira a etiqueta: a atualização tenta de novo, mesmo sem a `main` andar.

O git às vezes junta sem marcador dois arquivos que ficam incompatíveis. Por isso o Opus também pode ajustar arquivo que a PR mudou desde o merge-base (`ajustaveis`, em `scripts/fabrica/atualiza_git.py`), só no que a junção exige, e explica no comentário. Arquivo só da `main`, vedado (`scripts/freios/`, `.github/` e a configuração local), apagado, link ou binário segue travado.

## Depois de juntar

- Commit anterior com CLEAN: o CLEAN continua valendo, sem review; só os checks decidem. Exceção: se o Opus ajustou arquivo sem conflito, o commit novo segue para revisão; com o teto de duas revisões já gasto, para no chief. PR que ainda não tinha CLEAN segue para a primeira revisão dela.
- O que pede o `Sim do dono` ([quem dá o sim](revisao-de-protegido.md#quem-dá-o-sim)) continua pedindo no commit novo.
- Check de código reprovado vai a `agent:implement`, mesmo com `FABRICA_DESTRAVA` desligada. O `Sim do dono` pendente não segura o conserto: ele volta a ser pedido na mescla.
- Conserto de parecer sem achado sempre pede revisão: o código novo ninguém leu. Exceção: o pedido de prova, que só publica arquivo de teste e libera com o teste medido (`scripts/fabrica/prova_pedida.py`).

## Quando não junta

Com `FABRICA_DESTRAVA=ligada`, a PR fica em `agent:in-progress` com recibo e o [diagnóstico](diagnostico-de-falha.md) lê a execução (`scripts/fabrica/atualiza_falha.py`); `agent:blocked` vem do resultado dele ou do prazo. Sem a variável, ou em PR que já é um conserto da Fábrica, vai direto a `agent:blocked`.
