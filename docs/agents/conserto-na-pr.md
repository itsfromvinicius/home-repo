# Conserto depois da revisão

No caso comum, o Registro não exige formulário completo nem parecer. O laço só arma a mescla com revisão independente e os três checks verdes na ponta. Um comentário autorizado que começa por “Correção do registro” e identifica o SHA na primeira linha (7 a 40 dígitos) impede a mescla dessa versão. Para reprovar, prefira FINDINGS no SHA completo. Texto livre não é um mecanismo geral de veto.

Com FINDINGS há um conserto na mesma PR e uma conferência. Mesmo se o revisor já tiver corrigido parte, o registro leva o teste proposto quando disponível. O conferente repete o caso no SHA reprovado e na ponta final. O observador do conserto compara as duas versões, mas seu resumo não autoriza mescla. Falta de prova, falha ou arquivo grave alterado pelo revisor ainda podem exigir o chief.

A medição oficial ainda não faz parte de `implement` nem de `implement-pr`. O executor confiável deverá rodar entre a validação do código e o push, com os dois commits fixados e uma cópia isolada sem credenciais. O autor receberá os casos pendentes no próprio fluxo, sem abrir outra proposta nem consumir uma rodada adicional.

O leitor já aceita comentários de colaboradores com permissão de escrita. As duas primeiras linhas devem ser `Sobreviventes de mutação` e `Head: <SHA completo>`. Liste os casos nas linhas seguintes. Esses relatos e os ensaios locais orientam o reparo, mas não certificam a medição.
