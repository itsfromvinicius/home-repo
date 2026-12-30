# Conserto depois da revisão

No caso comum, o Registro não exige formulário completo nem parecer. O laço só arma a mescla com revisão independente e os três checks verdes na ponta. Um comentário autorizado que começa por “Correção do registro” e identifica o SHA na primeira linha (7 a 40 dígitos) impede a mescla dessa versão. Para reprovar, prefira FINDINGS no SHA completo. Texto livre não é um mecanismo geral de veto.

Com FINDINGS há um conserto na mesma PR e uma conferência. Mesmo se o revisor já tiver corrigido parte, o registro leva o teste proposto quando disponível. O conferente repete o caso no SHA reprovado e na ponta final. O observador do conserto compara as duas versões, mas seu resumo não autoriza mescla. Falta de prova, falha ou arquivo grave alterado pelo revisor ainda podem exigir o chief.

Mutação oficial ainda não integrada: o ponto é após validar a entrega de implement ou implement-pr e antes do push. Um executor confiável deve fixar base e ponta, medir em cópia isolada sem segredos e devolver os sobreviventes ao implementador antes de entregar, sem outra PR ou rodada extra. Na PR, o retorno já lê comentários de quem tem escrita com duas linhas iniciais: `Sobreviventes de mutação` e `Head: <SHA completo>`, seguidas dos casos. São dados para conserto, não prova oficial; mutantes locais também não substituem a medição.
