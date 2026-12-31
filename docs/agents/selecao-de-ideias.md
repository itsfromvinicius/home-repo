# Outras ideias: cinco para hoje

Cada cartão traz a ideia inteira, com o assunto acima. A linha de contexto vem da caixa: fato, origem ou início de rascunho. **Ver rascunho inteiro** aparece quando há rascunho e só carrega suas partes a pedido. **Aprovadas** é uma consulta separada, com acesso à ideia e ao rascunho, sem ações de decisão. Aprovar não publica. A decisão pede um post curto ao escritor. Em Posts ele entra para revisão, sem aprovação nem horário. O rascunho anexado à caixa continua disponível como antes, separado do post.

**Desfazer** não cancela a escrita nem remove edições. Cada versão mantém a origem porque `ideia_id` fica no post. Aprovar novamente reutiliza esse post.

Ao abrir a seleção, o app recupera pedidos interrompidos. Há duas vagas para o escritor, independentemente do tamanho da seleção. O texto fica na pasta da ideia até a gravação da revisão. Ao terminar, o app atualiza Posts.

Se aparecer um erro, o cartão identifica a ideia. Reabrir não tenta outra vez. Toque em **Tentar de novo** na ideia desejada. Sem cota, a tela avisa na primeira tentativa; na linha de comando o escritor continua esperando. Uma fonte externa sem data não passa pela validação.

Prova em WebKit: [erro em 390 × 664](ideia-rascunho/falha-664.webp) e [390 × 844](ideia-rascunho/falha-844.webp). Posts ao fechar, sem recarregar: [664](ideia-rascunho/posts-664.webp) e [844](ideia-rascunho/posts-844.webp).

**Já viraram post** coloca as publicações recentes no topo, em páginas de 20. O texto do histórico é normalizado; cada registro com ID aponta ao original. Anotações explícitas de publicação sem data ficam no fim. O fio de avaliação abre nessa aba, sem alterar a seleção.

**Ver resultado**, em cada publicação com ID, mostra a ideia original e as leituras feitas em três idades: 24 horas, 7 dias e 30 dias. A ideia vem só do `ideia_id` guardado no registro da fila ou na marca do robô, nunca do texto nem da peça. Sem esse vínculo, ou com dois vínculos diferentes, a tela diz que não há ideia anotada. Isso ocorre no envio manual, pois nele o identificador não fica guardado. As leituras vêm de `bruto/x-medicoes.jsonl`: idade não medida aparece como «sem leitura», métrica ausente não entra na linha e métrica nula ou que não é número aparece como «sem leitura», nunca zero. Registro malformado é pulado sozinho. Se a fila ou as marcas do robô estiverem inteiras ilegíveis, a lista abre e só o resultado diz «Resultado indisponível agora.». Consultar não grava nada.

A seleção de ideias traz até cinco pendentes, uma por assunto. Prioriza não vencidas e usa autoria, pontos e data como desempates. Exclui texto igual a aprovado, peça já publicada e texto ou rascunho próximo de publicação anterior. A comparação usa palavras normalizadas: coincidência integral ou pelo menos quatro termos comuns e dois terços de interseção sobre a união. Não é uma classificação semântica. Nenhuma exclusão muda a caixa.

A confirmação depende de HTTP 200. Sem ele, a tela consulta a seleção e mostra o que o servidor guardou. Se nada foi salvo, a ideia fica e o aviso não expira. **Desfazer** restaura a última decisão da seleção em andamento; o servidor exige o token ativo. O journal guarda ação, status HTTP e hora UTC. Não registra texto, IDs ou tokens.

```sh
journalctl --user -u meus-posts.service -g 'outras-ideias decisao='
```

`caixa-de-ideias/hoje.json` guarda a seleção e fica fora da caixa de decisões. O dia segue o fuso dos Posts. Reabrir conserva o fim do dia. **Ver mais 5** inicia outra seleção apenas por escolha explícita, sem repetir os cartões daquele dia. Nenhuma ideia é recusada ou apagada por essa escolha.

## Da ideia até o envio

O aceite inicia a escrita. Mesmo após a checagem editorial, o cartão aguarda a escolha de quem publica. **Marcar** confirma o conteúdo e reserva o horário. **Postar agora** confirma o conteúdo para saída imediata. Ambos dependem da identificação do aparelho pelo servidor. A votação antiga não serve para esses cartões.

Para cada tentativa, a fila guarda o identificador da sugestão, o cartão de revisão, o número da versão e a impressão digital do conjunto. Entram no cálculo a procedência, os identificadores, os textos, o conteúdo dos arquivos e as anotações da barra. A conferência vale também para cartões comuns. O servidor repete a comparação ao marcar, depois de consultar a conta e antes de cada envio ou clique. Um comentário, uma edição ou uma recusa invalida a autorização. Recuperar não reativa um toque anterior. Na barra, contam texto, imagens e alvo de cada anotação ativa. Apagar a anotação acrescentada restaura o conjunto original.

Quando falta confirmação do destino, os próximos posts aguardam. Verifique a conta antes de liberar a fila, sem reenviar manualmente. Os testes em `scripts/posts_x/test_envio_ideia.py` substituem a rede social por um servidor local.

A reserva local trava primeiro a pasta, depois o próprio arquivo de notas para leitura. O escritor precisa usar trava exclusiva nesse mesmo arquivo. Arquivo ausente significa barra vazia; linha inválida ou espera acima do prazo de 100 ms impede o envio. As travas são liberadas antes da rede ou do clique. Ainda pode entrar uma nota nesse intervalo. Não há garantia para outra máquina ou escritor que ignore a trava.

Agendas anteriores sem anotações continuam válidas. Havendo nota ou comentário sem comprovação, confira o cartão e confirme novamente: texto e horário ficam no registro. A abertura manual antiga também exige nova confirmação nesse caso. Antes de voltar a `88fbd5af`, interrompa os envios e retire os novos agendamentos. O executável anterior não reconhece os novos selos. Preserve caixa, revisão e fila, incluindo publicações e dúvidas.
