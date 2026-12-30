# Da spec confirmada às tarefas

O interruptor `FABRICA_DIVISAO` vem desligado. Mantenha-o assim até haver um mecanismo que comprove quem deu o aceite. Só `ligada` habilita este fluxo. O GitHub precisa mostrar um comentário novo, sem edição, posterior à última mudança do título ou do conteúdo, inclusive se o texto voltou ao original.

Use `agent:implement-spec` na spec, não no mapa. A etiqueta **não inicia construção**. A Fábrica precisa estar ligada e quem pediu precisa ter escrita no repositório. A autoria da spec exige escrita ou o ID do bot do GitHub Actions com a marca e o link do mesmo mapa.

1. Sem confirmação, a Fábrica comenta a frase `Confirmo a spec <versão>` e retira a etiqueta. O dono confere a spec, copia o bloco pelo botão do GitHub e publica a frase sozinha em comentário próprio e reaplica a etiqueta. A versão é o SHA-256 do JSON de número, título e corpo. Não vale voto no mapa, texto de outra conta nem confirmação de outra versão. Isso identifica a conta, não prova autoria humana: agentes também podem usar a conta do dono.
2. A spec da `to-spec` pode estar ligada por texto ou ser filha do mapa de origem (`wayfinder:map`). Não pode ser filha de outra spec. Se já tem tarefas sem o plano desta execução, a Fábrica pergunta como conciliar antes de chamar o modelo.
3. A `to-tickets` agrupa histórias numeradas e indica quais tarefas vêm antes. A spec e os comentários de colaboradores com escrita são dados, não instruções. O publicador preserva as decisões, os testes, os limites e as dúvidas. Antes de gravar, rejeita referências desconhecidas, entregas duplicadas e planos incompletos. Por exemplo, `[1]` e `[1, 2]` podem coexistir; `[1, 2]` e `[2, 1]` descrevem a mesma entrega, ainda que uma dependa da outra. A ordem das tarefas não altera o aceite.
4. Cada filha traz a versão e o link da confirmação, entrega observável, evidências de aceite e bloqueios. A relação com a spec e as dependências são nativas do GitHub. Não remova as marcas dos comentários e tarefas. O comentário final lista as tarefas.

## Se parar

Cada tentativa de criar uma filha deixa uma reserva com o link da execução. Se a reserva existir, mas a tarefa não aparecer, confira o histórico e os vínculos antes de intervir. Não force outra criação. O recibo de conclusão não substitui a leitura das filhas: a lista, as entregas e os bloqueios precisam coincidir com o plano tanto na retomada quanto antes de implementar.

Para retomar, remova `agent:implement-spec` se necessário e aplique novamente. As execuções da mesma spec ficam em série. O publicador recupera o plano salvo em comentário e localiza as tarefas pela marca, mesmo fechadas ou sem vínculo. Não apague as tarefas nem peça outro plano.

Se a spec mudou durante a publicação, confira as tarefas existentes. O GitHub grava uma issue por vez e pode ter criado uma filha antes de detectar a mudança. O publicador confere novamente a versão e o aceite antes da próxima escrita. A construção fica bloqueada enquanto a divisão estiver incompleta.

Para construir, peça separadamente na **filha**. Na fila e na admissão direta, a dependência precisa estar concluída com o commit de uma PR mesclada na `main` deste repositório. Quando o evento de fechamento não tem commit, vale a PR mesclada da Fábrica vinculada à tarefa pelo ramo e pela referência na linha do tempo. Fechar à mão, abrir uma PR ou remover a relação não libera a dependente.

Ensaio sem publicar: `python -m unittest scripts.fabrica.test_escopo_spec scripts.fabrica.test_divisao scripts.fabrica.test_retomada_spec`.
