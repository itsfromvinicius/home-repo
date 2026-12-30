# Outras ideias: cinco para hoje

Cada cartão traz a ideia inteira, com o assunto acima. A linha de contexto vem da caixa: fato, origem ou início de rascunho. **Ver rascunho inteiro** aparece quando há rascunho e só carrega suas partes a pedido. **Aprovadas** é uma consulta separada, com acesso à ideia e ao rascunho, sem ações de decisão. Aprovar não publica. A decisão pede um post curto ao escritor. Em Posts ele entra para revisão, sem aprovação nem horário. O rascunho anexado à caixa continua disponível como antes, separado do post.

**Desfazer** não cancela a escrita nem remove edições. Cada versão mantém a origem porque `ideia_id` fica no post. Aprovar novamente reutiliza esse post.

Ao abrir a seleção, o app recupera pedidos interrompidos. Há duas vagas para o escritor, independentemente do tamanho da seleção. O texto fica na pasta da ideia até a gravação da revisão. Ao terminar, o app atualiza Posts.

Se aparecer um erro, o cartão identifica a ideia. Reabrir não tenta outra vez. Toque em **Tentar de novo** na ideia desejada. Sem cota, a tela avisa na primeira tentativa; na linha de comando o escritor continua esperando. Uma fonte externa sem data não passa pela validação.

Prova em WebKit: [erro em 390 × 664](ideia-rascunho/falha-664.webp) e [390 × 844](ideia-rascunho/falha-844.webp). Posts ao fechar, sem recarregar: [664](ideia-rascunho/posts-664.webp) e [844](ideia-rascunho/posts-844.webp).

**Já viraram post** coloca as publicações recentes no topo, em páginas de 20. O texto do histórico é normalizado; cada registro com ID aponta ao original. Anotações explícitas de publicação sem data ficam no fim. O fio de avaliação abre nessa aba, sem alterar a seleção.

A seleção de ideias traz até cinco pendentes, uma por assunto. Prioriza não vencidas e usa autoria, pontos e data como desempates. Exclui texto igual a aprovado, peça já publicada e texto ou rascunho próximo de publicação anterior. A comparação usa palavras normalizadas: coincidência integral ou pelo menos quatro termos comuns e dois terços de interseção sobre a união. Não é uma classificação semântica. Nenhuma exclusão muda a caixa.

A confirmação depende de HTTP 200. Sem ele, a tela consulta a seleção e mostra o que o servidor guardou. Se nada foi salvo, a ideia fica e o aviso não expira. **Desfazer** restaura a última decisão da seleção em andamento; o servidor exige o token ativo. O journal guarda ação, status HTTP e hora UTC. Não registra texto, IDs ou tokens.

```sh
journalctl --user -u meus-posts.service -g 'outras-ideias decisao='
```

`caixa-de-ideias/hoje.json` guarda a seleção e fica fora da caixa de decisões. O dia segue o fuso dos Posts. Reabrir conserva o fim do dia. **Ver mais 5** inicia outra seleção apenas por escolha explícita, sem repetir os cartões daquele dia. Nenhuma ideia é recusada ou apagada por essa escolha.

Não há migração. Para reverter, retorne ao executável anterior e deixe `ideias.json` intocado.
