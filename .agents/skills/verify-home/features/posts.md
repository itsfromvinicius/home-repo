# Conferir a revisão de posts no celular

O dono abre o link dos posts em `/app/` e alterna entre Posts e Responder no topo. Para conferir, rode [o comando da skill](../SKILL.md), nunca esse link. O teste usa a tela de celular (390 × 844), não um aparelho físico.

## O que conferir

1. **Ler e anotar.** Na aba Posts, toque em duas frases distintas (`.papel .linha`), escreva uma nota por frase e guarde. Amplie a imagem, toque em anotar, marque o ponto a 25% da largura e 30% da altura e guarde a terceira. Antes de mandar, só o aparelho tem as notas. Toque em `[data-a=mandarNotas]`: um único pedido, três comentários na versão certa, com trechos e coordenadas, estado `mudando`. Confira os prints 40 a 43. Não prova que o escritor respondeu.
2. **Aprovar e marcar hora.** Em outra cópia, o caminho API já está escolhido. Leia o texto e veja a imagem do post ainda para revisar. Toque em `[data-a=quando]`, toque em `[data-a=outraHora]` daqui a dois dias no fuso da fila, digite 17:43 em `#outra-hora`, use essa hora e confirme em `[data-a=marcar]`. Marcar já aprova. Compare os prints antes-de-aprovar, hora-escolhida e marcado com a agenda no registro: aprovado, marcado no dia e hora escolhidos, zero envio. O aviso sozinho pode repetir a hora pedida mesmo se a fila recebeu outra.
3. **Responder.** Toque na aba: há um post por tela, com a resposta no pé, e deslizar leva ao próximo. No post com dois rascunhos, as abas Reply e Quote (`[data-ver]`) trocam o campo. Edite a resposta e a citação. Confira o destino da resposta (domínio, ID e texto) e da citação, copie a citação e abra os dois popups. O teste troca apenas o destino já conferido pelo ícone da cópia antes do clique e verifica se a imagem carregou. Recarregue: o texto editado e o registro de uso devem persistir. Só ao tocar em `[data-a=postei]` o cartão desaparece e o histórico registra `postei` com o ID e tipo da resposta. O texto fica na linha `usei` do mesmo ID e tipo; confira também a citação. Veja os prints responder-0 e responder-2. Não houve publicação.

## Isolamento e diagnóstico

[O teste](../scripts/test_posts.py) usa [a proteção comum](../scripts/test_prova.py), Playwright e WebKit do ambiente de vídeo. Cada caso inicia o servidor real em loopback na porta zero, X falso, pasta temporária e contexto novo. A primeira abertura espera a mesa ou o fim da lista; depois as asserções exigem dados. O Playwright recusa requisições fora da origem da cópia. No Linux com glibc e GCC, [loopback.c](../scripts/loopback.c) também intercepta resolução e conexões da libc no processo e nos filhos via LD_PRELOAD: qualquer tentativa negada deixa `rede-negada.txt` e reprova mesmo com testes verdes. Não é uma sandbox para código desconhecido. O aviso ao agente está desligado.

Se falhar, leia `resultado.txt` na pasta temporária `verify-home-*` impressa no início. Sem abertura, confira a instalação de Playwright e do WebKit nesse Python. Sem prints, não aceite como prova. O unittest fecha contextos, servidores e estado; os PNGs e o registro ficam fora desse estado.

## Notas da barra em duas telas

Prova complementar em cópias sintéticas, fora do comando da skill: `FOTOS_DA_TELA=$(mktemp -d) ~/video-venv/bin/python -m unittest scripts.posts_x.test_barra_app`. Em `barra-para-revisar`, `barra-mudando` e `barra-revisar`, confira que as notas de “Versão 1” e “Tela manual” aparecem juntas. A segunda não é uma revisão numérica, mesmo quando o identificador só contém dígitos. Os testes HTTP também conferem que uma edição invalida a aprovação anterior.

## Onde atualizar

- Tela e servidor: scripts/posts_x/telas, scripts/posts_x/app.py, scripts/posts_x/test_tela_pagina.py.
- Notas e agenda: scripts/posts_x/test_tela_anotar.py, scripts/posts_x/revisar.py, scripts/posts_x/marcar.py, scripts/posts_x/fila.py.
- Respostas: scripts/posts_x/responder.py, scripts/posts_x/test_tela_responder.py.
