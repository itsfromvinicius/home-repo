# Da spec confirmada às tarefas

Use `agent:implement-spec` na spec, não no mapa. A etiqueta **não inicia construção**. A Fábrica precisa estar ligada e quem pediu precisa ter escrita no repositório. A autoria da spec exige escrita ou o ID do bot do GitHub Actions com a marca e o link do mesmo mapa.

1. Sem confirmação, a Fábrica comenta a frase `Confirmo a spec <versão>` e retira a etiqueta. O dono confere a spec, copia o bloco pelo botão do GitHub e publica a frase sozinha em comentário próprio e reaplica a etiqueta. A versão é o SHA-256 do JSON de número, título e corpo. Não vale voto no mapa, texto de outra conta nem confirmação de outra versão. Isso identifica a conta, não prova autoria humana: agentes também podem usar a conta do dono.
2. A spec da `to-spec` pode estar ligada por texto ou ser filha do mapa de origem (`wayfinder:map`). Não pode ser filha de outra spec. Se já tem tarefas sem o plano desta execução, a Fábrica pergunta como conciliar antes de chamar o modelo.
3. A `to-tickets` recebe a spec e os comentários de quem tem escrita como dados. Só escolhe agrupamento e dependências entre histórias numeradas. O publicador confere se cada história aparece pelo menos uma vez. Reordenar não pede outra confirmação. Duas fatias podem compartilhar histórias, mas não repetir o mesmo conjunto, mesmo com dependências distintas. Omissão, acréscimo ou alteração interrompe a divisão antes da primeira tarefa. Decisões, testes, limites e dúvidas são copiados, não reescritos.
4. Cada filha traz a versão e o link da confirmação, entrega observável, evidências de aceite e bloqueios. A relação com a spec e as dependências são nativas do GitHub. Não remova as marcas dos comentários e tarefas. O comentário final lista as tarefas.

## Se parar

Para retomar, remova `agent:implement-spec` se necessário e aplique novamente. As execuções da mesma spec ficam em série. O publicador recupera o plano salvo em comentário e localiza as tarefas pela marca, mesmo fechadas ou sem vínculo. Não apague as tarefas nem peça outro plano.

Se a spec mudou durante a publicação, confira as tarefas existentes. O GitHub grava uma issue por vez e pode ter criado uma filha antes de detectar a mudança. O publicador confere novamente a versão e o aceite antes da próxima escrita. A construção fica bloqueada enquanto a divisão estiver incompleta.

Para construir, peça separadamente na **filha**. Na fila e na admissão direta, a dependência precisa estar concluída com o commit de uma PR mesclada na `main` deste repositório. Quando o evento de fechamento não tem commit, vale a PR mesclada da Fábrica vinculada à tarefa pelo ramo e pela referência na linha do tempo. Fechar à mão, abrir uma PR ou remover a relação não libera a dependente.

Ensaio sem publicar: `python -m unittest scripts.fabrica.test_escopo_spec scripts.fabrica.test_divisao`.
