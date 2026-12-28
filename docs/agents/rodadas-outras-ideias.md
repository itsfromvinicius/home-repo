# Outras ideias: cinco para hoje

Cada cartão traz a ideia inteira, com o assunto acima. A linha de contexto vem da caixa: fato, origem ou início de rascunho. Aprovar não publica. **Já viraram post** lê o histórico local de publicação. O fio de avaliação fica nessa aba. Sua volta conserva a rodada.

A rodada escolhe até cinco pendentes, uma por assunto. Prioriza não vencidas e usa autoria, pontos e data como desempates. Exclui texto igual a aprovado, peça já publicada e texto ou rascunho próximo de publicação anterior. A comparação usa palavras normalizadas: coincidência integral ou pelo menos quatro termos comuns e dois terços de interseção sobre a união. Não é uma classificação semântica. Nenhuma exclusão muda a caixa.

A confirmação depende de HTTP 200. Sem ele, a tela consulta a rodada e mostra o que o servidor guardou. Se nada foi salvo, a ideia fica e o aviso não expira. **Desfazer** restaura a última decisão da rodada; o servidor exige o token ativo. O journal guarda ação, status HTTP e hora UTC. Não registra texto, IDs ou tokens.

```sh
journalctl --user -u meus-posts.service -g 'outras-ideias decisao='
```

`caixa-de-ideias/hoje.json` guarda a rodada e fica fora da caixa de decisões. O dia segue o fuso dos Posts. Reabrir conserva o fim do dia. **Ver mais 5** inicia outra rodada apenas por escolha explícita, sem repetir os cartões daquele dia. Nenhuma ideia é recusada ou apagada por essa escolha.

Não há migração. Para reverter, retorne ao executável anterior e deixe `ideias.json` intocado.
