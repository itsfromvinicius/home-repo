# Conserto depois da revisão

PR com arquivo protegido tem travas a mais na mescla: veja [revisão de PR com arquivo protegido](revisao-de-protegido.md).

No caso comum, o Registro não exige formulário completo nem parecer. O laço só arma a mescla com revisão independente e os três checks verdes na ponta. Um comentário autorizado que começa por “Correção do registro” e identifica o SHA na primeira linha (7 a 40 dígitos) impede a mescla dessa versão. Para reprovar, prefira FINDINGS no SHA completo. Texto livre não é um mecanismo geral de veto.

Com FINDINGS o conserto sai na mesma PR. O limite é de duas revisões e dois consertos publicados na PR; rodada cancelada ou que falhou antes de publicar não conta, e três dessas param a PR; a segunda revisão só existe nos casos de [revisao-de-protegido.md](revisao-de-protegido.md). Mesmo se o revisor já tiver corrigido parte, o registro leva o teste proposto quando disponível. O conferente repete o caso no SHA reprovado e na ponta final. O observador do conserto compara as duas versões, mas seu resumo não autoriza mescla. Falta de prova ou falha ainda pode exigir o chief.

## Como sair de `agent:blocked`

1. Leia a nota do bot: ela informa motivo, responsável e condição de saída. O CLEAN do revisor vale mesmo quando ele consertou, e a PR avança. Na segunda revisão, conserto de código dele sem teste que falhe sem ele não ganha CLEAN: um comentário lista os commits e a execução, e entra `agent:blocked`. Se ainda houver achado, o registro FINDINGS sai primeiro, com esses commits, o `agent-implement-pr` faz o último conserto e o bloqueio entra depois dele, sem liberar.
2. Se falta o teste do conserto do revisor, o chief o completa no mesmo ramo. Depois entrega a ponta a outro revisor independente, que repete os testes dos achados e registra o parecer com `python -m scripts.freios.registrar_na_pr revisao --head <SHA completo>`.
3. O chief retira a etiqueta após CLEAN independente, prova quando exigida e checks verdes, sempre no mesmo SHA. Nenhum fluxo faz essa retirada. Ao receber o evento, `scripts/fabrica/passo.py` reavalia cada condição.

Commit novo, FINDINGS, "Correção do registro", prova ausente ou de outro SHA e `Exige pessoa: sim` sem `Sim do dono` continuam barrando, mesmo sem a etiqueta. Retirar a etiqueta antes do CLEAN não mescla: volta ao pedido normal de revisão, dentro do teto de rodadas.

A medição oficial ainda não faz parte de `implement` nem de `implement-pr`. O executor confiável deverá rodar entre a validação do código e o push, com os dois commits fixados e uma cópia isolada sem credenciais. O autor receberá os casos pendentes no próprio fluxo, sem abrir outra proposta nem consumir uma rodada adicional.

O leitor já aceita comentários de colaboradores com permissão de escrita. As duas primeiras linhas devem ser `Sobreviventes de mutação` e `Head: <SHA completo>`. Liste os casos nas linhas seguintes. Esses relatos e os ensaios locais orientam o reparo, mas não certificam a medição.
