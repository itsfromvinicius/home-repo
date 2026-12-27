# Home Repo

Skills que valem em qualquer repo e ponteiros para os outros.

Na primeira mensagem de cada sessão, rode `python scripts/crew.py mesa` e resuma ao usuário onde paramos: decisões pendentes, o que roda e o que travou.

## Verification checks

Nesta ordem, antes de dizer que a mudança está pronta:

1. `python -m unittest <módulos de teste do que mudou>`. A suíte inteira é do CI: `gh workflow run suite-a-pedido.yml --ref <branch>`.
2. `python scripts/freios/freios.py --tudo --sem-testes` (regras em `docs/freios.md`). Sem a opção, roda a suíte inteira.
3. `python -m scripts.mutar`: muda de propósito só as linhas que você mudou e vê se os testes percebem; nunca o arquivo todo. Skill `mutation-testing`.

Lint: `ruff check --config scripts/freios/ruff.toml .`.

Fronteiras: cada pasta com código é um módulo, e um módulo importa outro só pela entrada dele (o arquivo que ele expõe), sem ciclo. A lista está em `entradas` de `scripts/freios/fronteiras.json`. Confira: `python scripts/freios/freios.py --tudo --so fronteiras`.

Arquivo de código para em 20 mil bytes (~5 mil tokens); o que já passa não cresce. Desenho de módulo: skill `codebase-design`.

## About agent-browser

Dúvida sobre o que uma página faz ou mostra: abra-a num navegador de verdade e responda você, em vez de perguntar. `docs/agents/agent-browser.md`.

## When something breaks

| Sintoma | Causa e conserto |
| --- | --- |
| `Registro da PR` diz que não é o head | commit novo: peça revisão do head atual |
| PR travada com a última rodada verde | há rodada vermelha antiga: `gh run rerun <id> --failed` |
| Job de macOS `not acquired by Runner` | falta máquina no GitHub: rode de novo |
| `No module named 'cv2'` na VPS | use `~/video-venv/bin/python` |

Bug sem causa à vista, seu ou achado no caminho: skill `diagnosing-bugs`.

## Skills e issues

Um skill daqui age no repo do trabalho: glossário, ADRs, specs, tickets e pesquisas vão para ele, seguindo o `docs/agents/` dele. Ficam neste repo (`GLOSSARY.md` no lugar de `CONTEXT.md`) só quando a tarefa é sobre ele ou cruza repos. Skill novo entra aqui quando o usuário pedir. Tickets: `docs/agents/issue-tracker.md`.

## Ponteiros

- `wiki/index.md`: consulte antes de perguntar algo ao usuário; o duradouro sobre ele vai para a pasta pessoal (`scripts/pessoal.py`), fora deste repo, seguido de `python scripts/pessoal.py sincronizar`.
- Post do X: leia antes `docs/post-do-x.md`.
- Outro repo ou delegar a agentes: `docs/outros-repos.md`.
