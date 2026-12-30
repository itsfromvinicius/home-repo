# Spec a partir do mapa (`agent:spec`)

`scripts/fabrica/spec_do_mapa.py` gera a spec de um mapa concluído. Não chama modelo, não abre PR e não gasta cota.

- Recusa, com o motivo em comentário: issue sem `wayfinder:map`; filha aberta; etapa em aberto no mapa (`needs-a-human` ou `agent:explore`, `implement`, `in-progress`, `queued`, `blocked`); Fábrica desligada; quem etiquetou ou escreveu o mapa sem escrita.
- A spec copia as linhas com link de Decisions so far e Out of scope. Linha sem link, item de Not yet specified e filha fechada sem linha no mapa viram pergunta.
- A primeira linha, `Saiu do mapa [título](url).`, liga a spec à Frente na Mesa.
- Uma spec por mapa, mesmo fechada: a marca no corpo é procurada antes de criar. Para refazer, edite a spec.
- A etiqueta sai depois da resposta. Ela não põe `agent:implement-spec`; a divisão em tarefas é a issue #1124.

## Falta ligar

O workflow abaixo ainda não está em `.github/`; até lá a etiqueta não faz nada. Salve como `.github/workflows/agent-spec.yml`.

```yaml
name: Agent — Spec From A Map

on:
  issues:
    types: [labeled]

permissions:
  contents: read

concurrency:
  group: ${{ github.event.label.name == 'agent:spec' && format('agent-spec-{0}', github.event.issue.number) || format('ignore-spec-{0}', github.run_id) }}
  cancel-in-progress: false

jobs:
  spec:
    if: vars.FABRICA_AGENTES == 'ligada' && github.event.label.name == 'agent:spec'
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@fbc6f3992d24b796d5a048ff273f7fcc4a7b6c09
        with:
          persist-credentials: false
      - name: Gerar a spec
        env:
          GH_TOKEN: ${{ secrets.FACTORY_PAT }}
          FABRICA_AGENTES: ${{ vars.FABRICA_AGENTES }}
        run: python3 -m scripts.fabrica.spec_do_mapa
```

Depois: criar a etiqueta `agent:spec` no repo e usar no mapa #1014.
