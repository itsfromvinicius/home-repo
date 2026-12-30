# Referência sob demanda

Lint: `ruff check --config scripts/freios/ruff.toml .`.

Fronteiras: cada pasta com código é um módulo, e um módulo importa outro só pela entrada dele (o arquivo que ele expõe), sem ciclo. A lista está em `entradas` de `scripts/freios/fronteiras.json`. Confira: `python scripts/freios/freios.py --tudo --so fronteiras`.

Arquivo de código para em 20 mil bytes (~5 mil tokens); o que já passa não cresce. Desenho de módulo: skill `codebase-design`.

## When something breaks

| Sintoma | Causa e conserto |
| --- | --- |
| `Registro da PR` diz que não é o head | commit novo: peça revisão do head atual |
| PR travada com a última rodada verde | há rodada vermelha antiga: `gh run rerun <id> --failed` |
| Job de macOS `not acquired by Runner` | falta máquina no GitHub: rode de novo |
| `No module named 'cv2'` na VPS | use `~/video-venv/bin/python` |

Bug sem causa à vista, seu ou achado no caminho: skill `diagnosing-bugs`.
