# Como a Fábrica sabe que o sim na spec veio do dono

Pesquisa da [#1589](https://github.com/itsfromvinicius/home-repo/issues/1589), filha do mapa [#1586](https://github.com/itsfromvinicius/home-repo/issues/1586). Feita em 01/01/2027 sobre o commit `07a74c7b`. Nada foi implementado nem testado em aparelho real. Só rodei os testes locais da confirmação atual (`scripts.fabrica.test_escopo_spec` e `scripts.fabrica.test_divisao`): 36, todos passaram.

## Resposta curta

- **Use uma passkey do dono para assinar a versão exata da spec.** A tela é a de Decisões; quem confere é a Fábrica, com código da `main`.
- A prova passa a ser a assinatura, não a conta que publicou o comentário. Por isso funciona mesmo com robô, agentes e dono na mesma conta.
- A frase atual continua útil para mostrar a versão, mas sozinha não deve iniciar tarefas.
- O interruptor da [#1242](https://github.com/itsfromvinicius/home-repo/issues/1242) fica desligado até o teste do sim falso e o ensaio no celular passarem. A #1242 também exige um ensaio com mapa real.

## O que já existe

| Peça | O que já resolve | O que falta |
|---|---|---|
| [`escopo_spec.py`](https://github.com/itsfromvinicius/home-repo/blob/07a74c7b5261df199a41b3da43d92b8af992d7c0/scripts/fabrica/escopo_spec.py#L10-L26) | A versão é o SHA-256 de número, título e corpo. A frase de outra versão ou de outra conta é recusada. | Confere o login, não a pessoa |
| [`divisao.vigentes`](https://github.com/itsfromvinicius/home-repo/blob/07a74c7b5261df199a41b3da43d92b8af992d7c0/scripts/fabrica/divisao.py#L73) | Exige comentário sem edição e posterior à última mudança da spec | Idem |
| [`divisao.livre`](https://github.com/itsfromvinicius/home-repo/blob/07a74c7b5261df199a41b3da43d92b8af992d7c0/scripts/fabrica/divisao.py#L320) | Confere de novo versão, confirmação e plano antes de liberar cada tarefa | É o lugar natural para conferir também a assinatura |
| [`crew_sim.py`](https://github.com/itsfromvinicius/home-repo/blob/07a74c7b5261df199a41b3da43d92b8af992d7c0/scripts/crew_sim.py) | Prende o `Sim do dono` ao commit exato de uma PR | O Chief transcreve a fala; é registro, não prova de autoria |
| [`posts_x/dono.py`](https://github.com/itsfromvinicius/home-repo/blob/07a74c7b5261df199a41b3da43d92b8af992d7c0/scripts/posts_x/dono.py#L47) | Confere login e aparelho do dono pela Tailscale | Vale para a página local; não gera prova portátil |
| [`primeiro_envio.py`](https://github.com/itsfromvinicius/home-repo/blob/07a74c7b5261df199a41b3da43d92b8af992d7c0/scripts/posts_x/primeiro_envio.py) | O sim vale só para o vídeo e o texto vistos; se mudarem, pede outro | Idem |
| [Tela de Decisões](https://github.com/itsfromvinicius/home-repo/blob/07a74c7b5261df199a41b3da43d92b8af992d7c0/docs/decisoes.md) | Pergunta no celular, segundo toque para aprovar e recibo | O módulo de `--conversa`, que confere o dono, não foi encontrado no repositório nem lido |

A própria documentação já registra o limite: a confirmação ["identifica a conta, não prova autoria humana"](https://github.com/itsfromvinicius/home-repo/blob/07a74c7b5261df199a41b3da43d92b8af992d7c0/docs/agents/divisao-da-spec.md). A #1242 também diz que um comentário da conta compartilhada não comprova, sozinho, a identidade do dono.

A [#1243](https://github.com/itsfromvinicius/home-repo/issues/1243), sobre as rodadas de protótipo, pede a mesma base: sessão autenticada, identidade do dono conferida no servidor e prova de identidade fora do GitHub. Ver a pergunta aberta sobre isso no fim.

## Opções comparadas

| Opção | O que prova | Toque do dono | O que já existe | Serve? |
|---|---|---|---|---|
| **A. Frase no GitHub** | A conta e a versão | Copiar, colar e pôr a etiqueta | Tudo | Não, sozinha |
| **B. Aprovação por environment** | Que um revisor autorizado, ou um token dele, aprovou a execução | Um toque no GitHub | Os fluxos já aceitam um environment | Não, com a conta compartilhada |
| **C. Conta própria para os robôs** | Separa robô de dono, se nenhum agente puder usar a conta do dono | Nenhum novo por spec | Parte: a Fábrica já usa o bot do Actions em alguns passos | Boa melhoria, mas exige migrar todos os agentes |
| **D. Toque pela Tailscale** | Login e aparelho, para o servidor que recebeu o toque | Abrir a tela e tocar | Quase tudo, em `posts_x` | Boa porta de entrada, não a prova final |
| **E. Passkey sobre a versão** | Que a chave cadastrada aprovou aquela versão, com Face ID, digital ou código | Cadastro único; depois, um toque com Face ID por spec | A tela e a versão; faltam cadastro, assinatura e conferência | **Recomendada** |

### Por que não B

O GitHub permite exigir um revisor e impedir que quem iniciou a execução a aprove ([environments](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments)). A aprovação também pode ser feita pela [API, com token](https://docs.github.com/en/rest/actions/workflow-runs#review-pending-deployments-for-a-workflow-run). Com uma conta só, isso continua provando a conta.

### Por que não C agora

Ações feitas com token de instalação de um GitHub App [são atribuídas ao App](https://docs.github.com/en/apps/creating-github-apps/about-creating-github-apps/best-practices-for-creating-a-github-app). Isso separaria bem os autores, mas só vale como prova depois que todos os agentes deixarem a conta do dono. É uma mudança maior do que esta pergunta pede.

### Por que D não basta

O Tailscale Serve acrescenta a identidade de quem acessa e remove cabeçalhos iguais que cheguem prontos. A documentação recomenda que o serviço escute só em localhost ([Serve](https://tailscale.com/docs/features/tailscale-serve)). Isso informa o servidor local. A Fábrica roda no GitHub Actions e receberia só o relato desse servidor, não uma prova que ela mesma possa conferir.

### Por que E

- No WebAuthn, quem confere exige que o desafio assinado seja o esperado, além da origem, da assinatura e, quando pedido, do sinal de verificação do usuário ([§ 7.2](https://www.w3.org/TR/webauthn-3/#sctn-verifying-assertion)).
- A verificação do usuário pode ser biometria ou código ([definição](https://www.w3.org/TR/webauthn-3/#user-verification)).
- A conferência usa só a chave pública. A Fábrica não precisa guardar segredo novo.

**Limite:** a norma diz que a verificação não identifica uma pessoa concreta. Ela indica o mesmo usuário da chave, e quem compartilha o aparelho ou o código pode contar como o mesmo usuário. Passkeys também [podem ser sincronizadas](https://docs.github.com/en/authentication/authenticating-with-a-passkey/about-passkeys) entre aparelhos do dono.

## Recomendação

1. **Cadastro, uma vez.** O dono cria a passkey no celular e confirma o cadastro com o Chief presente. A Fábrica guarda só a chave pública.
2. **Pedido.** Quando a spec fica pronta, a Fábrica gera um pedido com repositório, número, versão e um valor aleatório novo. A norma [exige desafios aleatórios](https://www.w3.org/TR/webauthn-3/#sctn-cryptographic-challenges), então a versão sozinha não serve.
3. **Toque.** A tela de Decisões mostra a spec inteira daquela versão. "Aprovar" pede Face ID e assina um desafio calculado a partir do pedido.
4. **Recibo.** O resultado assinado chega à Fábrica, por exemplo num comentário da spec. Qualquer conta pode transportá-lo, porque a conta não é a prova.
5. **Conferência.** Código da `main` confere a assinatura na divisão e de novo antes de iniciar cada tarefa.
6. **Recusa por padrão.** Sem assinatura válida, a Fábrica não inicia nada e pede o sim de novo.

A norma sugere que o desafio dure pouco, e aqui o pedido pode esperar o dono por horas. A implementação precisa definir um prazo e guardar o pedido até ser usado ou substituído.

Condições para ligar:

- O conferidor, a chave pública e a tela do sim entram na lista `TRAVAS` de [`rigor.py`](https://github.com/itsfromvinicius/home-repo/blob/07a74c7b5261df199a41b3da43d92b8af992d7c0/scripts/fabrica/rigor.py#L22), que já exige o `Sim do dono` para mudar.
- Cadastrar ou trocar a chave não pode depender só de um comentário na conta compartilhada.
- Pedido novo para a mesma spec invalida o anterior. Retirar o sim impede novos inícios.
- O sim da spec não autoriza gasto, publicação, senha nem o que não tem volta. Esses continuam esperando o dono, como diz o mapa.

## O teste que mostra um sim falso sendo recusado

**Caso decisivo:** uma spec fictícia, com duas tarefas livres, recebe a frase `Confirmo a spec <versão>` correta, sem edição, publicada pela conta do dono, mas sem assinatura.

- **Hoje:** a confirmação é aceita. É o que o simulador de [`test_divisao.py`](https://github.com/itsfromvinicius/home-repo/blob/07a74c7b5261df199a41b3da43d92b8af992d7c0/scripts/fabrica/test_divisao.py) usa para liberar a divisão.
- **Depois:** zero tarefas iniciadas e um pedido de sim na tela.

O teste precisa falhar no código atual e passar com a mudança. Os demais casos usam uma chave de teste:

| Sim recebido | Resultado esperado |
|---|---|
| Assinatura válida, versão atual | Inicia as duas tarefas livres, uma vez cada |
| Assinatura válida, mas a spec mudou depois | Zero inícios |
| Assinatura de outra spec ou de outro repositório | Zero inícios |
| Assinatura de chave não cadastrada | Zero inícios |
| Assinatura sem verificação do usuário | Zero inícios |
| Assinatura de um pedido já substituído | Zero inícios |
| Conteúdo assinado alterado em um caractere | Zero inícios |
| O mesmo sim válido entregue duas vezes | Nenhum início a mais |

Os testes automáticos provam a recusa. Para a autoria, falta um ensaio real: o dono aprova uma spec de teste no iPhone e, em outra, cancela o Face ID. A primeira inicia; a segunda não.

## O que não foi comprovado

- O cadastro e o uso da passkey no iPhone, no endereço atual da tela de Decisões.
- Como o módulo de `--conversa` confere o dono, pois não o encontrei no repositório.
- Se o texto mostrado na tela é sempre o da versão assinada. A implementação precisa de um teste próprio para isso.
- Se o recibo assinado pode ficar num comentário público. A #1243 pede que a prova de identidade das rodadas de protótipo fique fora do GitHub; o Chief precisa decidir se a mesma regra vale aqui.

Detalhes de ameaça ficaram de fora de propósito, por ser um arquivo público. A revisão de segurança deve ser feita em privado antes de ligar.

## Termos vagos ou em conflito

- **Sim, confirmação, aceite e aprovação** aparecem para o mesmo ato, e nenhum está no glossário. "Aceite" também nomeia critérios de pronto.
- **`Sim do dono`** hoje é a linha registrada numa PR. O sim na spec é outra coisa e merece nome próprio.
- **Decisão**, no glossário, é uma pergunta que só o Dono responde. Falta dizer se aprovar uma spec é uma Decisão.
- **Recibo** pode ser entrega de mensagem, conclusão da divisão ou, aqui, prova assinada.
- **Fábrica** e **spec** são usados em toda parte sem definição no glossário.
