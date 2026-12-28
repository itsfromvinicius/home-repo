# Evidência por peça no check de escrita

O subcomando `escrita --avaliacao scripts/video/escrita/avaliacao.exemplo.json` imprime o JSON de `avaliacao.relatorio(entrada)`. A tela lê esse mesmo objeto. A amostra usa um forno fictício. Mantenha entradas e saídas locais privadas: incluem os textos. Essa leitura dispensa rede e não grava na fila. O comando habitual continua disponível. Fato, segurança e tamanho mantêm suas travas. Relatório não é recibo de aprovação.

## Identidade e histórico

Uma entrada por alternativa. `versao`, `formato`, `contexto` e `regras` são strings não vazias. Use versão exata, formato da peça publicada, selo do contexto (intenção, instruções, referências, modelo e, quando houver, continuidade gravada) e versão das regras usadas. O produtor atualiza esses selos quando o material muda. Em `pecas`, preserve ordem e texto exato, inclusive espaços. Cada peça tem `id` único estável e `tipo` como gancho, cena ou final. Não use a posição na tela como identidade se ela puder mudar.

`chave(entrada)` identifica o documento. `chave_peca(entrada, id)` inclui a peça e as duas vizinhas imediatas: uma edição invalida as junções. Quando a ordem da narração diferir da ordem dos objetos, inclua a continuidade real em `contexto`. Uma troca de versão, formato, contexto ou regras invalida o conjunto. Guarde a chave **na avaliação**, não ao exibir histórico antigo. Registros sem chave, de peça removida ou com chave diferente vão para `vencidas`, sem nota ativa. Uma versão vazia é representada por `pecas: []`.

Cada item em `avaliacoes` tem `peca`, `chave`, `criterio`, `origem` (`modelo` ou `regra`), `nota`, `trecho` literal da peça, `justificativa` e `alternativa`. A sugestão não substitui o texto. `notas` usa `origem: dono`; evidência é opcional. `anotar(entrada, id, criterio, nota)` retorna outra entrada com a nota humana editada. O chamador conserva as versões anteriores. Não grava no disco.

0 contradiz a intenção, 1 problema grave, 2 fraco, 3 cumpre, 4 forte, 5 referência. Não avaliado ou inaplicável: `null`, exibido como —. Não some nem tire a média. Voz e efeito são critérios distintos. Aprovação não prova persuasão; leitura de texto não significa que houve escuta de áudio.

## Reusar a revisão, não chamar outro juiz

- Pode fornecer as avaliações já calculadas ou usar os adaptadores abaixo. Não envie a mesma evidência pelas duas vias. `relatorio(entrada, cache)` aceita um dicionário privado controlado pelo chamador. Guarda apenas a derivação do código e do parecer por selo da entrada, tipo de check e resposta. Notas e avaliações fornecidas são relidas a cada vez. Descarte o dicionário ao fechar a sessão.
- `codigo: post`, `roteiro` ou `pagina` usa `do_codigo(entrada, tipo)` em uma passagem com as regras locais ativas. Um aviso localizável com motivo e sugestão recebe 2 como pista de fragilidade nesse critério, não gravidade objetiva. A ausência de aviso não dá pontos. Não duplique o mesmo trecho em frases, cenas e conjunto para contar alertas.
- `papel` é a resposta já obtida em `scripts.aprender.papel.revisar` (`decisao`, `motivos`), com `chave` do documento efetivamente revisado. Equivale a `do_papel(entrada, resposta, chave_revisada)`. Nunca atribua a chave de uma opção à resposta de um trio inteiro. `estado_papel` distingue `ausente`, `vencido` e `atual`. Sem selo exato não há reaproveitamento. `trecho` precisa identificar uma peça ou pertencer à `peca` explícita. Não atribua automaticamente um motivo ambíguo. `porque` e `troca` viram justificativa e alternativa. Só uma nota explicitamente fornecida é nota do modelo; `passa` e `refaz` não são notas. Preserve o parecer original inclusive se faltar evidência localizável.
