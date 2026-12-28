# Poda: conferir os guias de uma frente

```bash
python3 -m scripts.poda --tarefa "o que a frente faz" --ref origin/main docs/a.md docs/b.md
```

Os caminhos são a partir da raiz do repo, e a `--ref` é o estado anterior à mudança. O comando só lê: não toca nos arquivos, no índice nem nos objetos do git. Não é um freio e não reprova nada; sai com 0 quando rodou e com 2 quando não conseguiu rodar.

## O que sai

| Item | Como é decidido |
|---|---|
| Caminho quebrado | link Markdown (freio `links`) ou caminho entre crases cuja pasta existe e o arquivo não |
| Afirmação repetida | só linha igual nos arquivos recebidos; título, cabeçalho de tabela e bloco de código não contam |
| Instrução possivelmente sem efeito | sempre inconclusivo |
| Conteúdo não pertinente à tarefa | sempre inconclusivo |

«Novo» é o que a frente trouxe; «já na referência» existia antes dela.

## Limites

- Candidato não é permissão para apagar. Citação de arquivo de outro repo aparece como caminho quebrado.
- Uma poda só entra com teste comparativo de comportamento, proteção e custo; sem essa prova, inconclusivo.
- Não ver registro de uso não mostra desuso, e tamanho não mostra que dois textos dizem o mesmo.
- Só `.md` é lido. Fora dos arquivos recebidos nada é apontado, mesmo que cite um arquivo que a frente apagou.
- Nome de arquivo ou de pasta solto, sem a pasta de cima, não é conferido entre crases.

## Relações

Os guias afetados por um diff (#960) servem de lista de entrada. A medida do dia é da retro (#966). A revisão de arquitetura por período ou mudança de modelo (#936, #949) fica para outra entrega.
