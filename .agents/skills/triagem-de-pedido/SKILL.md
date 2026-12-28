---
name: triagem-de-pedido
description: Decidir a rota de um pedido ou comentário do dono antes de construir qualquer coisa. Use antes de abrir um worker de implement, fix ou prototype, e para cada comentário do dono.
---

Todo pedido e todo comentário do dono passam por aqui antes de virar worker. O resultado é uma rota, dita em `crew.py spawn --triagem "<rota>: <por quê>"` (o `spawn` recusa sem ela e guarda a rota no livro `state/crew/_revisoes.json`).

## Way Intent: o que muda para quem usa?

“Abrir a tela em até 2 s” é o resultado. “Talvez usar cache” sugere um meio; “tem de usar cache” exige. Se a intenção estiver clara, siga sem reconfirmar. Uma hipótese sua não autoriza execução.

Ao retomar pelo link, confira versão e andamento no mapa, spec ou ticket. Não duplique trabalho. Se mudou a intenção, mostre a diferença e revalide só os critérios afetados. Acrescente ali só a síntese publicável que falta. Mostre como testar.

Escolha a primeira rota aplicável:

1. **Overthinking ou overengineering?** Rota `nao`: só registre o motivo. O `spawn` com `nao` não abre worker.
2. **Uma escolha muda o resultado?** Consulte código, docs e issues. Se continuar aberta, `grill`: pergunte só isso. Para domínio, `grill-with-docs`; para decisões dependentes, `wayfinder`.
3. **Grande demais para uma tarefa?** Rota `wayfinder`: quebre em tickets antes de construir.
4. **É gosto (como deve parecer ou soar)?** Rota `prototipo`: protótipo descartável e voto do dono.
5. **Vale para muitos casos ou para um só?** Para um só, rota `nota`: uma linha onde o assunto mora, sem código.
6. **Custo contra ganho, e uma trava dura daria alarme falso e engessaria?** Se sim, rota `nota` ou score experimental, nunca trava dura.
7. **Vale para muitos casos, o código consegue pegar e o alarme falso é raro?** Rota `trava`: checagem determinística com teste de mutante.
8. **Nada acima?** Rota `fazer`: é uma mudança comum; siga o fluxo implement, review, fix, prova, merge.

Escreva o motivo numa frase com o número ou o fato que decidiu, não uma opinião. Um comentário do dono só vira trava quando a rota for `trava`.
