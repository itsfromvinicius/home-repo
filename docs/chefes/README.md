# Um chief por frente, com um superior

Nasce desligado: sem `python3 scripts/crew.py chefes ligar`, só há um chief e nada muda na rota dos avisos.

| Chief | Cuida de | Fala com o dono |
|---|---|---|
| superior (`chief`, Opus) | dono, prioridades e o que toca duas frentes; abre frentes | sim, só ele |
| [`chief-fabrica`](chief-fabrica.md) | home-repo, PRs, revisores, crew e a Software Factory em todos os repositórios | não |
| [`chief-x`](chief-x.md) | posts, respostas, artigos, app, robô da VPS, horários, análise | não |
| [`chief-youtube`](chief-youtube.md) | canal, vídeos, cortes, capas e as redes que recebem os vídeos | não |
| [`chief-gravacao`](chief-gravacao.md) | do roteiro ao vídeo pronto | não |
| [`chief-atencao`](chief-atencao.md) | página do dono, decisões com botão, avisos | não |
| [`chief-coletor`](chief-coletor.md) | WhatsApp, notificações, bookmarks, perfis, notícias e a voz do dono | não |
| [`chief-pm`](chief-pm.md) | PerpetualMiner, site, lojas e venda | não |

Os chiefs de frente usam Sonnet. Ordens: [superior](superior.md) e [guia comum das frentes](guia.md). Quem abre um chief de frente já carrega a skill `chief-of-staff`, o guia e o arquivo da frente; faltando um deles, a abertura é recusada.

## Quem decide o quê

| Assunto | Quem decide |
|---|---|
| Como fazer, quem faz, ordem do trabalho, qual teste, conserto | o chief da frente, sozinho |
| Merge que tem volta | o chief da frente; o código confere (abaixo) |
| Merge sem volta | o dono, levado pelo superior com a recomendação da frente |
| Contrato entre dois workers da mesma frente | os dois workers, direto |
| Assunto que toca duas frentes, prioridade entre frentes, máquina disputada | o superior |
| Gasto, publicação, o que não tem volta, gosto, mudança de escopo | o dono, levado pelo superior com uma recomendação |

## O que muda na comunicação

1. **Cada frente recebe só o que é dela.** Todo worker tem um chefe só, gravado na abertura. Pergunta e parada de worker vão para a caixa desse chefe; aviso de PR vai à Fábrica (tabela abaixo). Quem não tem marca vai pelo repositório; o resto é da Fábrica, com os avisos sem worker. Ao superior só chega o que uma frente manda, com o motivo na primeira palavra, e o que era de um chief que caiu. O código recusa ordem, resposta, fechamento e merge pedidos por outro chief.
2. **A mensagem do dono fura a fila.** Ela entra no passo seguinte do chief, mesmo no meio do trabalho. O pedido repassado a uma frente entra do mesmo jeito.
3. **Os workers falam direto entre si.** `crew.py tell <worker>` chega como `[colega ...]`, sem acordar o chief e sem valer como ordem. Entre máquinas diferentes, passa pelo servidor em até cerca de 1 minuto. Isto vale também com o piloto desligado.
4. **As frentes falam direto entre si.** `crew.py tell chief-x` chega como `[frente chief-pm]`, sem passar pelo superior. É informação ou pedido, nunca ordem. Se a outra frente caiu, o recado vai ao superior e diz para quem era.

| De | Para | Como | Vale como |
|---|---|---|---|
| dono | superior | página ou terminal | ordem |
| superior | frente | `chefes repassar` (pedido do dono, com recibo) ou `tell chief-pm` | ordem |
| frente | superior | `tell chief` com `SEM VOLTA`, `DECISÃO DO DONO`, `PROBLEMA` ou `RESUMO`; `chefes feito` | informação ou pergunta |
| frente | outra frente | `tell chief-x` | informação ou pedido |
| frente | worker dela | `tell <worker>` | ordem |
| worker | chief dele | `tell chief`; o código entrega ao chief certo | informação |
| worker | outro worker | `tell <worker>` | informação |

## Para onde vai cada aviso automático

| Aviso | Vai para |
|---|---|
| Worker parado, pergunta de worker, pergunta ao dono sem resposta há 24 h | o chief da frente do worker |
| PR pronta para merge | a frente dona, que a põe na fila, e `chief-fabrica` |
| PR pronta para revisão (também a dita por `crew.py pronto`), PR órfã ou em conflito, rotina | `chief-fabrica` |
| PR mesclada, worker fechado, espera na Fila, `main` verde, resumo | só `state/crew/resumo.md` |
| Fim de um `crew.py mesclar` | a frente que pediu; sem frente, `chief-fabrica` |
| Serviço dos posts (`x-posts:`, `relógio dos posts:`) | `chief-x` |
| WhatsApp, coletores e voz diária | `chief-coletor` |
| O chief que devia receber caiu | superior, uma vez |

As listas são `DA_FABRICA` e `SERVICOS`, em `scripts/crew_chefes.py`, e valem também para aviso vindo de outra máquina. Serviço que não está nelas cai na Fábrica.

## Merge que a frente faz sozinha

`crew.py mesclar` pedido por uma frente só entra na fila se tudo isto valer; senão a recusa diz o que faltou e como subir:

- a PR é da própria frente (pelo worker que abriu a branch) e está no home-repo; PerpetualMiner e o site publicam a partir da main;
- o corpo tem uma única linha `**Door:**`, e ela diz `two-way`, sozinho ou com `: git revert basta`; ressalva nela, ou "sem volta" em outra linha, segura a PR;
- o revisor confirmou a porta com a linha `Porta: two-way`, só com a palavra, no registro daquele commit; se um registro discordar, ela é sem volta;
- nenhum arquivo é trava, segredo, login, licença ou código que publica, nem link simbólico: valem os `VETOS` de `scripts/fabrica/porta.py` e os protegidos de `scripts/fabrica/agente.py`, os mesmos da Fábrica;
- o Registro da PR (revisão CLEAN e prova) vale para o commit conferido.

O vigia espera a CI inteira ficar verde, relê esta lista logo antes de juntar e junta só aquele commit. Se algo mudou, a PR sai da fila e a frente recebe o motivo. O código não lê a mudança para julgar se ela tem volta: isso é do autor e do revisor.

## Frente parada dorme

Depois de 20 minutos parada e com a caixa vazia, a frente tem o painel fechado e deixa de ocupar memória. Quando chega um pedido, um aviso ou uma pergunta, ela reabre na mesma conversa em até cerca de 1 minuto. Aviso de rotina guardado não a mantém acordada nem se perde: entra quando ela acordar. Se não abrir em 3 minutos, é tratada como queda: a caixa volta ao superior. Abre uma frente por vez, e só com 1 GiB de memória livre; até lá o recado espera na caixa dela.

## Como nenhuma mensagem do dono se perde

- A mensagem do dono vai sempre para o superior. O repasse copia o texto original do registro, com número (`R1`), destino e condição de pronto.
- A frente confirma com `chefes recebi`. Sem confirmação em 5 minutos, o superior é avisado com o texto inteiro.
- Se um chief de frente cai, a caixa dele volta para o superior sozinha, e o aviso da queda traz cada pedido aberto, mesmo os já confirmados.
- A mesma mensagem não vai inteira duas vezes: o segundo repasse exige `--texto` com a parte daquela frente.
- Com o piloto ligado, o vigia não para, mesmo sem worker aberto.
- `chefes desligar` devolve de uma vez os avisos ainda na caixa e lista os repasses abertos.

## Registro de pedidos

Nasce desligado e é independente de `chefes ligar`. A conversa geral e a entrada do projeto gravam no mesmo arquivo, `state/crew/_chief/intencoes.jsonl`: um pedido, um trabalho, um recibo.

| Quem | Como se identifica | Pode |
|---|---|---|
| chief geral | `CREW_CHEFE=chief` | `ligar`, `desligar`, `propor --projeto`, `responder`, `simular`, `alterar`, `despachar`, `unir`, `fechar` e `listar`, de todos os projetos |
| entrada do projeto | `CREW_PROJETO=<projeto>`, ou `CREW_CHEFE=chief-fabrica` (home-repo) | `propor`, `responder`, `alterar` e `listar`, só do próprio projeto |

Sem identidade, ou num worker, o comando recusa. A identidade evita engano, não é segurança. Maiúsculas e espaços em volta não mudam o projeto, e nenhum projeto pode se chamar `geral`.

- `crew.py intencoes propor --fala <id> --texto "..."`: a mesma fala, ou o mesmo texto num pedido aberto do projeto, não cria outro. Texto diferente volta `julgar` com as candidatas: pergunte ao dono. Sem resposta, pare. Para sim, repita com `--juizo I1 --versao N --confirmacao ID_DA_MENSAGEM`; para não, `--juizo nova --vista I1` (uma vista por candidata). `unir` também exige a referência da confirmação e o mesmo projeto. O chief responde pela referência, não há consulta ao chat.
- `crew.py intencoes responder I1 --versao N --escolha azul --nota fosco` registra a resposta sem executar nada. **Não se verificou quem respondeu.** `por` identifica a entrada que gravou, não o dono. O recibo declara `autoria_verificada: false`. `propor` devolve as respostas com suas versões; `listar` mostra também as falas.
- Ensaio do chief geral, **só com dados fictícios**: `crew.py intencoes simular I1 --versao 2 reservar --autorizacao ordem-7`. Use a versão da resposta, não a da última fala. O nome antigo `--revisao` ainda funciona; o campo gravado `revisao` não muda. A referência atesta autorização prévia no ensaio; não dá permissão real. Uma revisão tem uma tentativa e uma etapa simulada. Em registro antigo sem versão do conteúdo, se o pedido avançou depois da resposta, peça outra resposta antes de reservar.
- No mesmo comando, troque `reservar --autorizacao ordem-7` por `entregar --queda antes` ou `entregar --queda depois`. Ambos deixam início incerto. `conferir` consulta sem iniciar; `entregar` consulta antes de repetir e `--queda consulta` simula indisponibilidade nessa consulta. O destinatário simulado grava o início no mesmo arquivo, em escrita separada. ID e chave precisam coincidir na confirmação e no aceite. `fechar` também reconfere inícios e aceites. Se a confirmação faltar ou divergir, o pedido continua aberto e o início fica incerto. Isso não prova efeito externo único.
- Em conflito, use `conferir`. Se a divergência persistir, o chief geral pode desistir da tentativa: `crew.py intencoes simular I1 --versao 2 abandonar --prova parecer-7`. Registre onde se decidiu não repetir. O histórico e a divergência ficam em `listar`, com data e referência da desistência. Não há aceite novo, correção do destinatário ou reenvio. A tentativa fica bloqueada, mesmo se a resposta mudar. Para encerrar, use `fechar` com a versão atual do pedido; outro início exige nova resposta e reserva autorizada.
- `aceitar --prova teste-42` registra a referência verificada pelo chief, após o início. Veja resposta, reserva, confirmação e aceite em `listar`. Nova resposta ou conteúdo interrompe só o pedido afetado; confira a revisão incerta antes de reservar outra. Nada desfaz o início.
- Toda alteração do pedido (não do ensaio) sobe a versão; `responder`, `alterar`, `despachar`, `unir` e `fechar` pedem `ID --versao N`.
- `despachar ID --versao N --issue N` só anota a issue: o geral a abre com o id do pedido no corpo, depois de procurar se já existe. A Fábrica continua decidindo a vez.
- `fechar ID --versao N --nota "..."` devolve o recibo com todas as falas atendidas. Confira-as: um juízo «é o mesmo» errado esconde um pedido.

## Medidas do dia

| Medida | Hoje | Continua se |
|---|---|---|
| Mensagem do dono até entrar na conversa, metade das vezes | 286 s (104 mensagens, 24 e 25/12) | até 15 s |
| Mensagem do dono respondida, em 9 de cada 10 | não medido | até 60 s |
| Repasses sem confirmação em 5 minutos | não existe hoje | zero |
| Relatórios parados há mais de 1 hora | não medido | até 2 no dia |
| Ordem de chief errado que chegou a um worker | não medido | zero |
| Cota dos chiefs por relatório tratado | medir no passo 1 | igual ou menor que a de um chief só |

Volta na hora se uma mensagem do dono se perder, uma ordem contrária estragar trabalho ou algo sair sem o sim dele.

## Ligar e voltar

`ligar` recusa enquanto a troca de conversa (passo 1) não estiver ligada e com 3 trocas medidas.

As frentes nascem dormindo; não é preciso abrir uma a uma.

```
python3 scripts/crew.py chefes ligar
python3 scripts/crew.py chefes passar chief-x <workers de posts abertos no home-repo>
python3 scripts/crew.py chefes situacao
python3 scripts/crew.py chefes desligar
```
