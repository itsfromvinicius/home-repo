# Da spec confirmada às tarefas

Use `agent:implement-spec` na spec, não no mapa. A etiqueta **não inicia construção**. A Fábrica precisa estar ligada e quem pediu precisa ter escrita no repositório. A autoria da spec exige escrita ou o ID do bot do GitHub Actions com a marca e o link do mesmo mapa.

1. Sem confirmação, a Fábrica comenta a frase `Confirmo a spec <versão>` e retira a etiqueta. O dono confere a spec, copia o bloco pelo botão do GitHub e publica a frase sozinha em comentário próprio e reaplica a etiqueta. A versão é o SHA-256 do JSON de número, título e corpo. Não vale voto no mapa, texto de outra conta nem confirmação de outra versão. Isso identifica a conta, não prova autoria humana: agentes também podem usar a conta do dono.
2. A spec da `to-spec` pode estar ligada por texto ou ser filha do mapa de origem (`wayfinder:map`). Não pode ser filha de outra spec. Se já tem tarefas sem o plano desta execução, a Fábrica pergunta como conciliar antes de chamar o modelo.
3. A `to-tickets` recebe a spec e os comentários de quem tem escrita como dados. Só escolhe agrupamento e dependências entre histórias numeradas. O publicador confere se cada história aparece pelo menos uma vez. Reordenar não pede outra confirmação. Omissão, acréscimo ou alteração interrompe a divisão antes da primeira tarefa. Decisões, testes, limites e dúvidas são copiados, não reescritos.
4. Cada filha traz a versão e o link da confirmação, entrega observável, evidências de aceite e bloqueios. A relação com a spec e as dependências são nativas do GitHub. Não remova as marcas dos comentários e tarefas. O comentário final lista as tarefas.

## Se parar

Retire a etiqueta se ainda estiver presente e reaplique. O grupo de concorrência é por spec. Um comentário com o plano vem antes da primeira filha; a marca na issue permite reencontrá-la, inclusive fechada ou ainda sem vínculo. A retomada usa o plano registrado, sem nova geração nem limpeza manual. Uma edição da spec com divisão já iniciada exige conciliação, não cria outra série de tarefas. A API não oferece uma transação entre issues: uma edição concorrente à gravação pode deixar uma filha parcial; o fluxo relê a versão e a confirmação antes de gravar de novo e a implementação exige a conclusão da divisão.

Para construir, peça separadamente na **filha**. Na fila e na admissão direta, a dependência precisa estar concluída com o commit de uma PR mesclada na `main` deste repositório. Quando o evento de fechamento não tem commit, vale a PR mesclada da Fábrica vinculada à tarefa pelo ramo e pela referência na linha do tempo. Fechar à mão, abrir uma PR ou remover a relação não libera a dependente.

Ensaio sem publicar: `python -m unittest scripts.fabrica.test_escopo_spec scripts.fabrica.test_divisao`.
