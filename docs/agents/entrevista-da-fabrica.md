# Entrevista da Fábrica

Na [#1269](https://github.com/itsfromvinicius/home-repo/issues/1269), o dono escolheu duas portas. A etiqueta
`agent:grilling` pede a entrevista de uma ideia sem tipo nem pai (a saída `grill-with-docs` do explore) ou de um
filho `wayfinder:grilling` de mapa aberto. Para abrir um mapa a partir de uma ideia sem tipo nem pai, use
`agent:wayfinder`. Não troque a etiqueta durante a entrevista. As duas são atendidas
por `agent-entrevista.yml`, não pelo lote de pesquisa. O repositório precisa ser público, com a Fábrica ligada,
permissões de escrita da conta publicadora e as etiquetas de tipo já criadas.

Responda **em um novo comentário** começando com `Rodada N: `, em que N é o número da rodada. Só envie
conteúdo público. A primeira resposta válida **registrada no GitHub** ganha. Comentários editados, robôs, contas sem escrita
e respostas fora da rodada não valem. A mesma conta pode publicar e responder: a Fábrica começa com um
marcador HTML, nunca com o prefixo de resposta. Não apague nem edite o histórico.

A cada rodada, os documentos resolvidos vão para `entrevista/N`. Só `sim` na lista final confirma; para
corrigir, escreva a mudança em vez disso. Se houver documentos, sai uma PR. A entrevista do filho registra
o resultado no mapa e fecha o filho. A da ideia sem mapa publica o link da lista final, retira
`agent:grilling` e `needs-a-human` e espera o dono pôr `agent:implement`. Na ideia, confira o destino, depois as decisões em aberto e por fim
o plano de criação. A confirmação cria o mapa, os filhos e os bloqueios, sem iniciar nenhum. Sem neblina,
o entrevistador explica por que o mapa é dispensável e encerra a conversa.

## Encadeamento a partir do explore

Desligado por padrão. Com `FABRICA_SELETOR=ligada`, o explore já põe `agent:grilling` (saída
`grill-with-docs`) e, na saída do Wayfinder, `agent:wayfinder` na ideia. Desligado, ele para em `needs-a-human` e o dono clica a
etiqueta. A saída direta continua pondo `agent:implement` sozinha, como antes.

## Retomada

Para retomar após queda, reexecute o evento no Actions e confira o histórico. Não remova as marcas
de criação do mapa e dos filhos: elas permitem recuperar os IDs antes de ligar as dependências. Se o
ticket ou o mapa mudar durante a geração, a proposta antiga é recusada; confira o novo contexto.

## Ponte da VPS (desligada por padrão)

A rodada deve abrir numa página Lavish, e o Actions não serve Lavish. Quem abre a página é esta ponte, numa máquina com servidor Lavish. Enquanto ela não estiver agendada, a rodada existe só no comentário.

`python -m scripts.fabrica.ponte_rodada` faz **uma** varredura a partir da raiz do repositório.
Só agendar depois de autorizar o ensaio. Use um único timer sem sobreposição, na cópia confiável da VPS,
com a mesma conta do `FACTORY_PAT` autenticada no gh, `GITHUB_REPOSITORY`, `lavish-axi` no PATH,
`LAVISH_AXI_NO_OPEN=1`, `LAVISH_AXI_STATE_DIR` do servidor e `ENTREVISTA_ORIGEM` com a origem privada
do Lavish (esquema, host e porta, sem caminho). Autorize somente o dono a abrir a página.
O acesso permite registrar respostas com a identidade da ponte. Não divulgue o endereço:
o único canal de encaminhamento é `crew.py tell chief`.

O timer lê os envios da sessão pelo caminho exato de `.lavish/entrevista-N-R/index.html`. Não rode outra
ponte para a mesma página. O Actions não espera a página. Na próxima varredura, a página respondida troca
o formulário pelo aviso. Se a verificação de privacidade local recusar a resposta, não a contorne.
Confira o erro da varredura antes de retomar. Não copie respostas privadas em logs ou tickets.
