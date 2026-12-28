# guias

Diz quais guias de verificação conferir por causa de um diff. Só lê o git, não roda aplicativo e não chama modelo.

```bash
python -m scripts.guias --base origin/main
python -m scripts.guias --base 1347cfc8^1 --cabeca 1347cfc8
```

Sai em JSON. Para cada arquivo do diff vale o primeiro grupo que couber:

| Grupo | Quando |
|---|---|
| `conferir` | um guia cita o arquivo, pelo nome novo ou antigo |
| `nada` | fora de `scripts/video`, ou só teste |
| `superficie_sem_guia` | comando ou página sem guia |
| `cobertura_desconhecida` | o resto de `scripts/video` |

`nao_verificadas` lista os comandos que nenhum guia cita. `caminhos_externos` só conta as citações de fora do projeto. Sai com 2 quando não dá para responder (ref, guias ou comandos ausentes).

Aponta o que reler; não prova que o texto está certo. Uma pasta citada vale para tudo dentro dela. Nome solto repetido (`index.html`) não conta como citação. O resto de um comando (os arquivos que ele importa) fica em `cobertura_desconhecida`.

## Onde rodar em sombra

Ao lado dos freios em `.sandcastle/agent-workflows/review/prompt.md`, sem virar check. Ainda não está ligado: por ora, rodar à mão em PR já mesclada, com `--base <merge>^1 --cabeca <merge>`.
