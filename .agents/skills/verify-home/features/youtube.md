# Primeiro envio ao YouTube: conferir o sim e desistir

Use o comando de YouTube [da skill](../SKILL.md). [O teste](../scripts/test_youtube.py) gera um MP4 azul e silencioso com FFmpeg e abre a tela de aprovação no WebKit a 390 × 844. Não rode `subir`. O teste não entra no YouTube nem usa a pasta, a porta ou os avisos do dono.

## O que conferir em `Provas:`

1. **01-corte**: o vídeo toca e pausa. Confira o título, a descrição em duas linhas e os textos de cada rede. A tela diz que o vídeo será não listado no YouTube e que o sim nas outras redes vale só para o texto.
2. **02-desatualizado**: com a tela aberta, o teste troca apenas o texto do X no disco. Clique em **Aprovar vídeo e textos** com a versão antiga. O servidor deve recusar (409), sem aprovação nem aviso ao agente. A página mostra que algo mudou e exibe “Outra versão no X.”.
3. **03-aprovado** e **04-reaberto**: aprove o conteúdo atualizado e recarregue. O recibo de aprovação continua visível, o botão de aprovar some e o `sim` em `estado.json` corresponde à versão atual.
4. **05-desisti**: escreva um recado de duas linhas e clique em **Não subir assim**. Depois de recarregar, deve ser possível aprovar de novo. Em `resultado.txt`, confira o estado relido do disco: `sim` e `link` vazios, recado inteiro. Só dois avisos locais, aprovação e desistência. O recibo sozinho não prova que o recado chegou inteiro.

## Limites e manutenção

A [proteção comum](../scripts/test_prova.py) e o [bloqueio de rede](../scripts/loopback.c) continuam ativos. O player também usa URLs `blob:` da própria origem temporária, internas ao navegador. A prova termina antes do envio: não testa autenticação, upload, visibilidade real nem prevenção de envio duplicado.

- Tela: scripts/posts_x/telas_envio/index.html.
- Versão do conteúdo, resposta e estado: scripts/posts_x/primeiro_envio.py. Testes relacionados: scripts/posts_x/test_primeiro_envio.py.
