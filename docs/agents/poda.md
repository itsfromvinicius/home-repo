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
| Instrução possivelmente sem efeito | comando `python`, `bash`, `sh` ou `node`, também em bloco de código, cujo script ou módulo do repo não existe; o resto é inconclusivo |
| Conteúdo não pertinente à tarefa | guia sem nenhuma palavra (4 letras ou mais, com ou sem «s» no fim) da `--tarefa`; o resto é inconclusivo |
| Linha que saiu | linha da referência, de qualquer tamanho, que não está em nenhum guia recebido |
| Custo de leitura | bytes dos guias recebidos, na referência e agora |

«Novo» é o que a frente trouxe; «já na referência» existia antes dela.

## Revisão de arquitetura

Por período ou mudança de modelo, a `--ref` é o estado do começo do período ou de antes da troca:

```bash
python3 -m scripts.poda --cenario arquitetura --tarefa "revisar os freios" --ref origin/main docs/freios.md scripts/freios/segredo.py
```

À saída acima somam-se, por arquivo recebido, a fronteira (módulo e entrada em `scripts/freios/fronteiras.json`) e os consumidores (quem cita o caminho ou importa o módulo); e a sobreposição de linhas com os outros guias do repo. A fonte canônica é só candidata: a mais citada do grupo; no empate, inconclusiva. Import relativo não é visto.

## Limites

- Candidato não é permissão para apagar. Citação de arquivo de outro repo aparece como caminho quebrado.
- Uma poda só entra com teste comparativo de comportamento, proteção e custo; sem essa prova, inconclusivo.
- Não ver registro de uso não mostra desuso, e tamanho não mostra que dois textos dizem o mesmo.
- Só `.md` tem o texto analisado. Linha movida para um guia que você não passou aparece como saída. Fora dos arquivos recebidos nada é apontado como quebrado, mesmo que cite um arquivo que a frente apagou.
- Linha que perdeu uma cópia e continua em um guia recebido não aparece como saída: confira se a seção que a perdeu ainda está protegida.
- Comando com alvo depois de `-m unittest`, de opção com valor (`-W ignore`) ou chamado por `./` não é conferido.
- Fronteira, consumidores e sobreposição são do estado de agora; a `--ref` só muda o resto da saída.
- Nome de arquivo ou de pasta solto, sem a pasta de cima, não é conferido entre crases.

## Relações

Os guias afetados por um diff (#960) servem de lista de entrada. A medida do dia é da retro (#966). A revisão de arquitetura é a de #936 e #949.
