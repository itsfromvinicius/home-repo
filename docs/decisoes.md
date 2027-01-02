# Decisões do dono

Uma decisão por tela, no celular e no computador. O agente preenche um JSON; o HTML é um só (`scripts/decisoes/`).

## O que chega a ele

Medido até 24/12/2026: de 94 perguntas para o dono, o chief respondeu 36 sozinho. Em 158 falas dele sobre decisões, 39 avisavam que a resposta já tinha sido dada, 13 queriam saber o que ainda dependia dele, 12 cobravam o endereço da página e 8 diziam que o texto não estava claro.

1. **Só o que é dele**: gosto, dinheiro, publicar, o que não volta atrás e mudança de rumo. O resto o chief decide e conta depois.
2. **Uma pergunta, uma resposta.** Link, aviso e lista de perguntas não são decisão.
3. **Mostre a diferença.** Imagem, vídeo e texto se comparam lado a lado; número se mostra grande.
4. **Sempre recomende**, com o motivo em até 8 palavras.
5. **Diga o que acontece se der errado.**
6. **Não pergunte de novo.** Respondida sai da fila; dúvida nova é pergunta nova.

## Perguntar

`python scripts/crew.py ask --para dono --slide caminho.json --recommend "a opção recomendada" "a pergunta"`

| Campo | Regra |
|---|---|
| `pergunta` | até 12 palavras |
| `opcoes` | 2 ou 3, cada uma com `nome`; para comparar, todas com `imagem`, todas com `video` ou todas com `texto` |
| `recomendada`, `motivo` | o nome de uma opção; motivo em até 8 palavras |
| `se_errar` | dá para voltar atrás? |
| `visual` | `numeros`, `placar` ou `imagem`; dispensado quando as opções se comparam |
| `tipo`, `efeito` | `gasto`, `publicar`, `merge` ou `sem-volta`; cada opção leva `"aprova": true` (faz) ou `"nada": true` (não faz nada); não combina com `pagina` |
| `saber`, `prazo`, `trava`, `pagina` | opcionais |

Com `tipo`, só a opção `nada` vale com um toque; as outras pedem o segundo, na tela e no servidor. Pergunta sem slide: "Fazer o recomendado" também pede. Texto escrito e envio de página do Lavish nunca aprovam: chegam como comentário.

Tudo que aparece na tela vai entre aspas, até número. O comando recusa o que foge disso e diz o motivo. Arquivos são copiados para `state/crew/_decisoes/midia`.

## Paradas da Fábrica

Com `--conversa`, o servidor lê a cada 5 minutos as issues e PRs abertas com `needs-a-human` deste repo e aplica as respostas a cada 30 s (`scripts/crew_destrava.py`, `scripts/fabrica/paradas_do_dono.py`).

| O que espera | Na tela | Depois da resposta |
|---|---|---|
| Sim para mesclar | a primeira frase de `Muda` como título, com `Muda`, `Blast Radius` e `Desfazer` do cartão, a prova que o sim adia e, se houver, a pergunta que a revisão deixou em "Para o dono decidir"; Pode entrar / Não entra | o mesmo caminho do `crew.py sim`; com Não, fica parada e o chief sabe |
| Sim para publicar mudança de fluxo | o mesmo cartão, escrito pelo agente que fez a mudança, e o aviso de que aprovar só abre ou atualiza a PR; mesmas opções | publica pelo mesmo caminho |
| Pergunta de produto da atualização | a pergunta, a recomendada e a alternativa | a opção vai à descrição da PR, e `agent:update-branch` é pedido de novo |
| Protótipo à espera de escolha | as versões e "Abrir versões" | a escolha fica na issue e a etiqueta sai |
| Qualquer outro caso | nada | o chief recebe o motivo, uma vez |

"Abrir versões" abre `/prototipo/<N>` no próprio servidor, só com a pergunta aberta, e lê o `prototipo.html` no commit do ramo `etapa/<N>` visto quando a pergunta foi criada (`scripts/crew_prototipo.py`). A página roda isolada (`sandbox allow-scripts`): não lê nem responde Decisões, não usa rede nem armazenamento. Se a leitura falha, a tela diz isso.

Pergunta de agente vem num bloco lido por código (`scripts/fabrica/pergunta_do_dono.py`), com `pergunta`, `opcoes`, `recomendada`, `motivo` e `se_errar`; só vale de conta que escreve no repo ou do robô. Sem bloco válido, ou falando de gasto, publicação, senha ou permissão, vai ao chief. Vale o mesmo para a pergunta da revisão: área proibida, ou pedido do dono sem a pergunta escrita, vai ao chief.

O título tem até 12 palavras, sem nome de arquivo, número nem termo técnico (`titulo_claro`); o número da issue ou PR é só um link. Título que foge disso, ou cartão sem `Muda`, `Blast Radius` ou `Desfazer`, vai ao chief com o motivo.

O sim vale para o commit mostrado: com ponta nova nada é aplicado e a pergunta volta. Ao GitHub vão o nome da opção e a data; o texto escrito vai ao chief e não aprova. Etiqueta retirada ou PR fechada tira a pergunta da tela. O recibo mostra "Fábrica destravada" ou "Não deu: o GitHub recusou", e o que falhou por queda é tentado de novo. Depois que a aplicação começa, a resposta não se troca.

## A volta

O mesmo servidor abre `/volta`. Cada entrega pronta tem **Testar** (a linha `Testar:` do `## Summary` da PR, só `https://` ou caminho do próprio servidor) ou, sem ela, as imagens da `## Evidence` hospedadas no GitHub (a de nome "antes" só abre no toque em **Antes**). Sem endereço e sem imagem, a entrega fica no fim, só como informação, sem pedir avaliação nem contar. A avaliada sai da lista e do número e vai para **Já respondidas**, fechada, onde dá para trocar a resposta; com tudo avaliado e nada sem terminar, a tela diz "Não falta nada". **Ficou bom** e **Pedir ajuste** ficam em `state/crew/volta_respostas.json`, só com `--conversa`, e nada vai ao GitHub; o ajuste (até 1500 letras) vai ao Chief com a tarefa e a PR, e a rodada repete se ele não atendeu (`scripts/crew_volta_respostas.py`). No topo, três números: entregas para testar, sem terminar e decisões pendentes (que leva à tela de Decisões, sem repetir a pergunta). A lista **Não terminou** diz, por tarefa, o motivo em uma frase e se o dono precisa agir; o motivo vem da tabela fixa de `scripts/fabrica/motivos_da_volta.py`, e o que ela não conhece aparece como "Parou, e a Fábrica ainda não disse por quê". Se a última leitura falhou ou passou de 15 minutos, a tela avisa e não afirma que tudo está pronto. Abaixo, a frase do resultado e a lista **Pronto para testar** da spec confirmada mais recente que tenha tarefas. Entrega pronta é tarefa fechada como concluída com a PR dela mesclada na main: a que a fechou com `Closes` ou, com `Refs`, a da Fábrica no ramo dela. Fechar à mão sem essa PR não conta. O texto é o campo `Muda` do cartão dela. O servidor lê o GitHub do `origin` do clone de 5 em 5 minutos, com o login do `gh`, e mostra a última leitura boa com a hora (`scripts/crew_volta.py`, `scripts/fabrica/painel_da_volta.py`).

## Seguida sem resposta

Quem segue uma opção antes de o dono responder registra na própria Decisão o que fez:

`python scripts/crew.py decisoes D12 --seguida --pr home-repo#34`

Fica em `seguida`: a `opcao` (a recomendada, ou a de `--opcao`), o link da `pr` e o `merge`. Sem merge ainda, o servidor da página confere a PR de 5 em 5 minutos e completa. O registro é feito na máquina do chief, com o número da Decisão lá; em outra máquina o comando recusa. Decisão com `tipo` não se segue: espera o dono. O registro não autoriza seguir nem reverte nada.

A Decisão continua aberta na página, mesmo com o Worker fechado ou com mais de 7 dias. Quando a resposta chega, o aviso ao chief (ou a saída do `crew.py answer`) traz a PR e o commit de merge; se ela for diferente, o chief escolhe entre reverter e trocar por uma entrega nova.

## Marcar várias

Um toque responde na hora. "Marcar várias" troca o toque por marcação: com duas ou mais marcadas, "Enviar" abre a observação (opcional) e manda uma resposta só. Enquanto marca, "Escrever" some, porque mandaria só o texto. O registro guarda os nomes em `marcadas` e o que ele escreveu em `observacao`. Não aparece em pergunta com `tipo` (gasto, publicar, merge, sem volta) nem em "Fazer o recomendado", e o servidor recusa. Com `pagina` aberta a tela só mostra "Abrir"; fechada a página, as opções voltam e podem ser marcadas.

## O recibo

Ele só vê o que o servidor confirmou:

| Na tela | Quando |
|---|---|
| **NÃO enviada** | está guardada no aparelho, e a página tenta de novo sozinha |
| **Salva** | está gravada em `state/crew/decisions.jsonl` |
| **Chief leu** | o aviso, com o código do recibo, entrou na conversa do chief, e ele falou depois |
| **Em andamento**, **Feita** | alguém rodou `crew.py decisoes D12 --andamento` ou `--feita` |

Trocar ou desfazer zera o recibo e avisa quem já tinha recebido a resposta.

## Anotar

"Anotar" é um interruptor (tecla A; Esc desliga). Ligado, a tela muda de cor, cada toque abre uma nota e os botões não votam. Tocar em outro lugar salva a nota e abre a próxima. O modo continua ao mudar de pergunta e ao recarregar.

Nota é comentário: não responde nem aprova. As da mesma pergunta chegam juntas, em um aviso só, depois de 20 s sem mudança. Nota mudada ou apagada depois do aviso gera outro.

## O fim

A última tela lista respostas e notas e tem o botão "Encerrar". Ele só confirma depois de o servidor gravar e então abre o endereço de `--volta`. A tela não tem o botão de conversa com o chief; com `--conversa`, o Encerrar continua avisando o chief. O link "Painel da volta" leva a `/volta` em qualquer estado.

## Ensaio com perguntas de issues

Antes de ligar as issues à página (#897), o dono testa com três perguntas reais:

`python -m scripts.decisoes_ensaio --origem https://<máquina>:<porta>`

Ele usa a porta 8458 (`--porta`) e sai pela tailnet com `tailscale serve`. O estado fica em `~/.cache/ensaio-decisoes`: nada chega ao chief, a um agente ou ao GitHub. O ensaio não confere quem responde: qualquer um que abra pela tailnet pode. `--respostas` mostra o que foi respondido, escrito ou anotado. Para outras perguntas, `--perguntas <pasta>` com um slide por arquivo e `--pasta` nova.

"Concluídos", no topo, só existe no ensaio: abre na mesma tela a busca e a lista, sem o limite de 48 h, e "Voltar" devolve a pergunta em que ele estava. Traz as respondidas, as de "Não sei" (como "Sem resposta") e os mapas inventados de `scripts/decisoes_ensaio/tela/mapas.json`, que não lê issue nenhuma. A situação de cada mapa, na ordem em que vale:

| Situação | Quando |
|---|---|
| **PR aberta** | a PR do mapa está aberta |
| **Entrega em uso** | há prova com data que já chegou e referência `#N` ou `https://` (só o formato é conferido) |
| **Falta prova** | a PR fechou, ou há prova sem data ou referência que valha |
| **Mapa resolvido** | ainda sem PR |

## Ensaio de duas rodadas (#1025)

Prova do caminho GitHub → Lavish → recibo → próxima pergunta com evento e Lavish falsos. Cada comando trata um evento e encerra:

`python -m scripts.rodadas_ensaio --pasta <pasta nova> evento.json`

O evento tem `acao` (`abrir`, `votar` ou `pular`) e `issue`. `abrir` leva `perguntas`, cada uma com `pergunta`, `versao`, `tipo` e `slide`; os outros dois levam `pergunta`, `versao`, `envio` e, no voto, `opcao`. Os tipos são os do wayfinder; `benchmark` entra como pesquisa experimental, sem vencedor. Os exemplos estão em `scripts/test_rodadas_ensaio.py`, que roda no CI.

- Simulado: evento do GitHub, Lavish, link da página e toque do dono.
- Executado: a lógica da página de Decisões e o estado em disco, um processo por evento.
- Não executado: gatilho real do GitHub Actions, Lavish real, VPS e a página no navegador.
- Lacuna: o workflow que ligaria o GitHub ao Lavish não existe. Nenhum arquivo de `.github/workflows/` abre a rodada, recebe o voto ou publica a próxima pergunta; o formato do evento acima é só do ensaio.

Cada issue tem um link em `superficie-privada.json`, na pasta do ensaio, com as perguntas que ainda faltam; ele não é impresso. Nada é fechado, entregue a chief ou agente, nem vira implementação. A próxima pergunta é a seguinte entre as Decisões que faltam; a resposta não cria pergunta nova.

## Servir

`python scripts/crew.py decisoes --servir --origem https://<máquina>:<porta> --conversa <conversa.py> --volta https://<página dele>`

A página abre só em 127.0.0.1 e sai pela tailnet com `tailscale serve`, nunca por funnel. Com `--conversa`, só o dono responde; sem ela, quem abre a página pela tailnet responde, e o que pede segundo toque é recusado.

Quando um `.py` da raiz de `scripts/` muda (testes não contam; das subpastas, só os arquivos de `FORA_DA_PASTA`, em `scripts/crew_recarga.py`), o servidor para de aceitar, espera até 120 s pelos pedidos abertos e pela rodada em andamento, e sai com código 0. O serviço da máquina precisa subi-lo de novo mesmo após saída sem erro (no systemd, `Restart=always`).

Limite: pergunta feita no PC ou no Mac chega só com o texto; o slide é criado nesta máquina.
