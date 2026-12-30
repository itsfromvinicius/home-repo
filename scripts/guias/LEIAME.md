# guias

O comando lê o diff no Git e indica os guias de verificação afetados. Nenhum aplicativo ou modelo é acionado.

```bash
python -m scripts.guias --base origin/main
python -m scripts.guias --base 1347cfc8^1 --cabeca 1347cfc8
```

Sai em JSON. Para cada arquivo do diff vale o primeiro grupo que couber:

| Grupo | Quando |
|---|---|
| `conferir` | o próprio guia mudou ou um guia cita o arquivo pelo nome novo ou antigo |
| `superficie_sem_guia` | entrada de comando ou página sem guia, inclusive se a CLI ganhou um comando sem citação |
| `cobertura_desconhecida` | outro arquivo de produção de `scripts/video` ou módulo Python do repo que o vídeo importa diretamente |
| `nada` | mudança alheia ou só teste sem citação |

Um guia adicionado, alterado, movido ou removido entra com `linhas` vazias no motivo próprio. As linhas de outras citações continuam separadas. Em `scripts/video/cli.py`, `comandos_novos` identifica as entradas novas sem citação, mesmo se reutilizarem um módulo antigo. `nao_verificadas` lista todos os comandos sem citação. `caminhos_externos` só conta as citações de fora do repo.

Quando o diff inclui Python fora de `scripts/video`, o comando lê em lote as fontes de produção do vídeo nos dois commits. Examina `import` e `from` sem executar o código. Não segue atalhos, importações dinâmicas ou dependências indiretas. Sai com 2 se não puder responder, por exemplo por falta de guias ou por erro de sintaxe nas fontes analisadas.

Aponta o que reler; não prova que o texto está certo. Uma pasta citada vale para tudo dentro dela. Nome solto repetido (`index.html`) não conta como citação. Uma importação por si só não indica qual guia reler.

## Custo observado

Na VPS, o comando comparou cada um dos 12 últimos merges da main até `29489605` ao respectivo primeiro pai. Cada comparação usou um processo local, sem modelo. A duração mediana foi 2,20 s; a maior, 2,68 s. O pico de memória residente atingiu 18,8 MiB. Fila e falsos alarmes ficaram fora da medição.

## Onde rodar em sombra

Ao lado dos freios em `.sandcastle/agent-workflows/review/prompt.md`, sem virar check. Ainda não está ligado: por ora, rodar à mão em PR já mesclada, com `--base <merge>^1 --cabeca <merge>`.
