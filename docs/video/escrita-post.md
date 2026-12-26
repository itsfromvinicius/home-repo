# O check de escrita no post

O que só vale com `--tipo post`. O resto está em [check de escrita](escrita.md); o caminho do post, em [post do X](../post-do-x.md).

## A primeira linha

`primeira-linha`, de 26/12, só em post, só avisa. Acusa a primeira linha sem "you" nem "your" e a que abre como lei geral.

| Ruim | Bom |
|---|---|
| "I redid my bakery's window" | "Your bakery's window is hiding the bread" |
| "You can tell good bread by the crust" | "How do you even know your bread is good?" |

Medida em 26/12, só na primeira parte de cada post: calou nos 5 aprovados e acusou 7 dos 12 recusados ou devolvidos. No mesmo grupo, `uma-pessoa`, `conversa` e a lista "people", "everyone", "developers" mal acusam alguma coisa, nem nos aprovados nem nos outros: não separam. A amostra é pequena e a regra nasceu dela.

## O lado `volta` só avisa

O lado `volta` pergunta se o post pode chegar ao dono: `p-agora`, `p-viveu`, `p-espanto` e `p-esconde`. Com dois "não", o check escreve `AVISO` e sai com 0. A `p-so-ele`, que exige o repo dele mesmo em post aprovado, saiu do post e continua em roteiro e página.

Por algumas horas, em 26/12, dois "não" devolviam o texto. Nos 17 posts da primeira medida ele devolvia 1 ou 2 dos 5 aprovados e 10 dos 12 outros. Com os textos novos que o dono julgou no mesmo dia, a conta não passou na regra escrita antes: no máximo 2 dos 8 bons e pelo menos 8 dos 12 novos recusados ou com nota, nas duas rodadas.

| Rodada | Bons que voltariam | Recusados ou com nota, novos, que voltariam |
|---|---|---|
| primeira | 3 de 8 | 9 de 12 |
| segunda | 4 de 8 | 9 de 12 |

Os 8 bons são os 5 aprovados antigos e 3 novos. Dos 3 novos, voltariam os dois que são opinião ou dica direta: as perguntas pedem um fato vivido, e ele gosta de opinião sem fato.

Post em inglês sem primeira pessoa ("I", "my", "mine", "me") não leva o `AVISO` do lado `volta`: é opinião ou dica. As perguntas rodam do mesmo jeito, os motivos saem na tela e as respostas ficam no caderno.

| Nas mesmas respostas, 1ª e 2ª rodada | Aviso em todos | Sem os de opinião ou dica |
|---|---|---|
| Bons com aviso, de 8 | 3 e 4 | 1 e 2 |
| Outros com aviso, de 24 | 19 e 19 | 16 e 16 |

A regra nasceu desses textos. Ela só fica se, em 8 bons novos ou mais, no máximo 1 em cada 8 levar aviso. O custo: um post genérico sem primeira pessoa também sai sem `AVISO`. Em português nada mudou, porque não foi medido.

Post de um bloco só não ganhou régua própria. Havia dois, os dois com quatro "não", ele gostou da ideia dos dois, e nenhum foi recusado: falta com o que comparar.

O lado recebe só o texto, sem a persona nem as falas. A resposta do lado fica no [caderno dos posts](../../scripts/aprender/README.md#caderno-dos-posts), ao lado da decisão do dono. Ele só volta a barrar se uma conta com textos novos separar.

Em resposta a alguém só o `p-agora` conta, e a pessoa é quem escreveu antes; esse caso não foi medido. Bio não conta um fato: ignore o aviso. Roteiro e página não têm esse lado.

## A economia de Neon

Ordem do dono em 26/12: gastar menos Neon na revisão, sem afrouxar pergunta nem regra. Quem conta é o código (`scripts/video/escrita/guardadas.py`):

| Momento | O que roda |
|---|---|
| Rascunho: `--so-codigo`, ou post sem `--post` | Só o código |
| Texto escolhido para o dono: `--post ID` | A revisão inteira, uma vez |
| O texto mudou depois da revisão | Só os lados que reprovaram (um "não" ou um achado) ou que têm pergunta sem resposta ou sem prova no texto, uma vez |
| Mudou de novo | Nada: o comando avisa, e o texto vai ao dono com o aviso |
| O dono devolveu ou recusou o post, pelo caderno | A conta recomeça |

- **Resposta guardada:** o mesmo texto, no mesmo lado, com o mesmo modelo e as mesmas perguntas, nunca é pedido de novo. Vale para post, roteiro e página. A pergunta, os padrões e a spec contam; o selo do caderno, a persona e as falas não.
- **Não é guardado:** falha de cota, resposta cortada e resposta que pulou uma pergunta. Repetir o comando com esse texto pede apenas os lados que faltaram.
- **Onde fica:** `~/.local/state/home-repo/neon/`, em arquivos com permissão 600.
- **Fora da conta:** `comparar`, que mede o revisor e precisa repetir, e o revisor de `scripts.aprender.papel`.
- **Limite:** quem inventa outro ID para o mesmo post escapa do teto. A resposta guardada continua valendo.
