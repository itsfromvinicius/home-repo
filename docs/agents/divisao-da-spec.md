# Da spec confirmada às tarefas

A divisão requer `FABRICA_DIVISAO=ligada`. Sem essa configuração, o fluxo fica inativo. Há duas verificações distintas:

1. Conferência manual (Chief): só habilite o desmembramento se o dono aprovou expressamente no chat a redação vigente. A automação desconhece essa conversa.
2. No GitHub, o programa exige um comentário de aprovação sem edições, posterior à última mudança do título ou do corpo da spec. Restaurar o texto anterior não recupera o aceite.

Para [fechar ou reabrir a spec e o mapa](fechar-cadeia.md) automaticamente, configure também `FABRICA_CADEIA=ligada`. Criar tarefas não habilita essa automação.

Use `agent:implement-spec` na spec, não no mapa. A etiqueta **não inicia construção**. A Fábrica precisa estar ligada e quem pediu precisa ter escrita no repositório. A autoria da spec exige escrita ou o ID do bot do GitHub Actions com a marca e o link do mesmo mapa.

## Issue comum, sem mapa

Também dá para dividir uma issue que não saiu de mapa:

- autor: o dono do repositório ou o `github-actions[bot]`;
- texto com o pedido e uma seção `## Pronto quando` (ou `## Critérios de aceite`, `## Critérios de pronto`, `## Critérios`), um critério por item de lista, inclusive sob subtítulos dela; exemplo em bloco de código não conta;
- sem pai e sem a etiqueta `wayfinder:map`: tarefa já dividida não é dividida de novo.

Cada critério faz o papel da história: precisa aparecer em ao menos uma tarefa. As demais regras abaixo valem igual, inclusive a confirmação da versão pelo dono. Quando falta decisão (confirmação, pedido, critérios, como conciliar tarefas que já existem ou o modelo devolve `[]`), a Fábrica pergunta na issue, põe `needs-a-human` e retira a etiqueta de divisão. Responda na issue e reaplique `agent:implement-spec`; a divisão concluída retira `needs-a-human`. A issue comum não fecha sozinha com as filhas.

## Passo a passo

1. Sem confirmação, a Fábrica comenta a frase `Confirmo a spec <versão>` e retira a etiqueta. O dono confere a spec, copia o bloco pelo botão do GitHub e publica a frase sozinha em comentário próprio e reaplica a etiqueta. A versão é o SHA-256 do JSON de número, título e corpo. Não vale voto no mapa, texto de outra conta nem confirmação de outra versão. Isso identifica a conta, não prova autoria humana: agentes também podem usar a conta do dono.
2. A Fábrica cria a spec como filha do mapa de origem (`wayfinder:map`). No [POST de criação](https://docs.github.com/en/rest/issues/issues#create-an-issue), `parent_issue_id` recebe o `id` inteiro do mapa, não seu `number`. A divisão ainda aceita specs antigas ligadas só por texto, mas o [fechamento automático](fechar-cadeia.md) exige o vínculo nativo. A spec não pode ser filha de outra spec. Se já tem tarefas sem o plano desta execução, a Fábrica pergunta como conciliar antes de chamar o modelo.
3. Se a spec marca um comentário de perguntas, a divisão exige o texto correspondente publicado pelo bot. Se ele sumiu ou mudou, a confirmação sozinha não libera a divisão. A preparação inclui a skill original `to-tickets`, o contrato e apenas título, corpo da spec e comentários selecionados (de quem tem escrita e o de perguntas verificado). A redação roda em diretório temporário sem ferramentas. Não consulta código, glossário, decisões externas nem links.
4. O contrato pede `[]` se faltar contexto indispensável ou for preciso mudar algo confirmado. Sem plano salvo, essa resposta não cria tarefa: a Fábrica comenta a recusa na spec e retira a etiqueta. Confira o contexto antes de repetir. Se mudar a spec, obtenha aceite da nova versão. O publicador reconhece o sinal, não consegue detectar sozinho toda omissão de contexto.
5. O comentário de plano mostra a divisão inteira em ordem: título, bloqueios por posição e entrega. A confirmação vale para a spec, não há liberação tarefa a tarefa. Cada história precisa aparecer ao menos uma vez; entregas diferentes podem ter as mesmas histórias. Uma preparação técnica pode não ter história. Em mudança larga, expandir antes dos lotes de migração e contrair só depois de todos. O publicador confere números, cobertura e repetição do texto da entrega, não equivalência de paráfrases.
6. Cada filha aponta para a spec e a confirmação e traz só o comportamento, critérios próprios e bloqueios. O vínculo e as dependências são nativos. Repetimos os bloqueios no corpo para leitura e não aplicamos `ready-for-agent`: a construção é um pedido separado. Não remova as marcas dos comentários e tarefas. O comentário final lista as tarefas.

**Proposta, não disponível:** no modo rascunho, a etiqueta apenas comentaria a lista numerada, sem marca de plano retomável, reservas nem filhas. O Chief poderia avaliar tamanho, bloqueios e possíveis junções ou divisões antes da primeira publicação.

## Início automático

Quem iniciar tarefas sozinho deve pedir a lista a `scripts.fabrica.assinatura.iniciaveis`, rodando o código da `main`. Além da cadeia acima, ela exige o sim assinado: a passkey do dono sobre repositório, número, versão da spec e o sorteio do último pedido. A frase sozinha não basta. O pedido é um comentário sem edição do Actions (`comentario_do_pedido`); o recibo é `<!-- sim-assinado -->` e, na linha seguinte, o JSON com `id`, `clientDataJSON`, `authenticatorData` e `signature`, de qualquer conta. Pedido novo invalida o anterior; não há prazo.

`scripts/fabrica/passkey_do_dono.json` guarda só o que é público: `rpId`, `origem` e, em `chaves`, o id de cada passkey com a chave pública ES256 (SPKI em base64). Vazio, nada começa sozinho. A divisão e o pedido manual de construção não mudam.

Ainda faltam, antes de ligar: quem inicie as tarefas, o cadastro, a tela que mostra a spec e assina, e o ensaio no celular. Apagar no GitHub um pedido mais novo faz o anterior voltar a valer.

## Se parar

Antes de salvar o plano, a Fábrica verifica se cada tarefa cabe numa issue, reservando espaço para os números das dependências. Cada tentativa de criar uma filha deixa uma reserva com o link da execução. Se a criação ficar incerta:

1. Aguarde o fim da execução indicada na reserva. Confira no log da publicação se o pedido de criação chegou ao GitHub. Procure a tarefa nas issues abertas e fechadas, inclusive sem vínculo, pelo título `#<spec> · <índice>:` e pela marca `tarefa-da-spec` no corpo. Compare a versão e o índice com o plano e confira as filhas da spec.
2. Se encontrou a tarefa, preserve a reserva e a issue. Retome para recuperar os vínculos. Se houver divergência ou ainda não souber se a criação ocorreu, pare e peça conferência. Uma busca vazia ou uma resposta perdida não comprovam que nada foi criado.
3. Só se confirmar que não houve criação, apague na spec **apenas o comentário de reserva daquela tentativa** (`criacao-da-spec`, mesma versão e índice). Preserve o plano, a confirmação, as outras reservas e as tarefas. Reaplique a etiqueta para retomar.

O recibo de conclusão não substitui a leitura das filhas: a lista, as entregas e os bloqueios precisam coincidir com o plano tanto na retomada quanto antes de implementar. Filhas manuais sem marca nem título da Fábrica, cujo pai não tem plano registrado, continuam sujeitas aos bloqueios nativos, não ao recibo da divisão.

Para retomar, remova `agent:implement-spec` se necessário e aplique novamente. As execuções da mesma spec ficam em série. O publicador recupera o plano salvo em comentário e localiza as tarefas pela marca, mesmo fechadas ou sem vínculo. Não apague as tarefas nem peça outro plano.

Se a spec mudou durante a publicação, confira as tarefas existentes. O GitHub grava uma issue por vez e pode ter criado uma filha antes de detectar a mudança. O publicador confere novamente a versão e o aceite antes da próxima escrita. A construção fica bloqueada enquanto a divisão estiver incompleta.

Para construir, peça separadamente na **filha**. Na fila e na admissão direta, vale a mesma [prova da cadeia](fechar-cadeia.md): o último fechamento da dependência deve vir da PR com `Closes`, mesclada na `main`, com origem e destino neste repositório. A dependente também anda quando a dependência está fechada como concluída e tem, na linha do tempo, uma PR da Fábrica do ramo dela mesclada na `main`, mesmo com `Refs`, ou quando a dependência segue aberta e a entrega dela na `main` declara `Entrega: falta só a prova` (`docs/fabrica-mapa.md`, quadro 1D); nada disso fecha a cadeia. Fechar à mão sem essa PR, abrir uma PR ou remover a relação não libera a dependente.

Quando a fila recusa um pedido por algo que não se resolve sozinho (título `#N · M:` sem registro, plano que mudou, vínculo inválido, dependência fechada sem entrega), ela comenta na issue, uma vez por motivo, o que fazer. O log da fila diz o motivo de cada pedido que ficou de fora; espera por vaga, hora ou dependência aberta não gera esse comentário.

Ensaio sem publicar: `python -m unittest scripts.fabrica.test_mapa_ate_entrega scripts.fabrica.test_escopo_spec scripts.fabrica.test_divisao scripts.fabrica.test_retomada_spec`.
