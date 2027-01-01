# O que já dá para desfazer sozinho quando outra entrega entrou por cima

Pesquisa da #1588 (mapa #1586). Código lido na main em `07a74c7b`, em 01/01/2027. Nenhum ensaio novo foi feito: os números são da #1149.

## Resposta

Hoje a Fábrica não desfaz nem troca sozinha uma entrega que já está na main. O git sabe reverter; falta à Fábrica saber quando, o quê e se é seguro. Com outra entrega por cima, recomendo como padrão uma entrega nova que troca a escolha.

## O que existe hoje

| Peça | O que faz | O que não faz |
|---|---|---|
| `git revert` [1] | cria um commit que inverte outro e preserva o histórico; em merge, exige `-m` | pode dar conflito; não conhece dependência entre entregas |
| `git merge-tree` [2] | calcula uma junção sem tocar nos arquivos nem no índice; sai com 0 se limpa e 1 se há conflito | não roda testes nem prova que o resultado funciona |
| `gh pr revert` [3] | reverte uma PR; aceita título, corpo e rascunho | a ajuda não diz o que ocorre com conflito |
| Página de Decisões [4] | se a resposta já entregue é desfeita ou trocada, avisa: "Pare o que começou por causa dela e espere a nova" | não reverte nem abre PR |
| Main vermelha [5] | avisa e registra a falha | não reverte; uma escolha trocada, por si só, não deixa a main vermelha |
| `Door: two-way` / `one-way` [6] | o autor declara se há volta; `one-way` espera o `Sim do dono` | vale para a mescla; não achei nova conferência quando outra entrega entra por cima |
| `python -m scripts.fabrica` [7] | orienta a reverter por PR | é só texto de ajuda |

A Fábrica mescla com `--merge` [8]. Por isso, reverter uma entrega inteira é reverter um commit de merge: `git revert -m 1 <merge>`.

## Os quatro casos

### 1. Entrega isolada

- **Funciona hoje:** o revert do git. No ensaio da #1149, a mudança saiu e o resto ficou intacto, mesmo com a main andando no meio [9].
- **Falta:** disparar a partir da nova resposta, achar a PR certa, abrir a PR de reversão e passá-la pelos checks e pela revisão. Não achei exceção para reversão nessas regras.
- **Como saber:** nenhuma entrega posterior usa ou edita o que ela trouxe, o ensaio do revert sai limpo e os testes passam.

### 2. Entrega com outra por cima

| Situação no ensaio da #1149 [9] | Resultado |
|---|---|
| A posterior edita as mesmas linhas | conflito; o procedimento parou |
| A posterior depende da primeira, com teste | o teste falhou; o procedimento parou |
| A posterior depende da primeira, sem teste | foi para a main com testes verdes e quebrou no uso |

- **Funciona hoje:** reverter quando não há conflito nem dependência. No histórico real, 35 de 60 merges saíam sem conflito de texto e 25 conflitavam. Nenhum teste rodou nos 35: 58% não é taxa de sucesso.
- **Falta:** saber quais entregas se apoiam na primeira. A Fábrica lê bloqueios nativos entre issues para ordenar a fila [10], mas isso só mostra a dependência que alguém declarou.
- **Como saber:** antes da tarefa não dá para garantir, porque depende do que entrar depois. A conferência precisa ser refeita na hora de desfazer.
- **Reverter as duas**, da mais nova para a mais antiga, é uma alternativa, mas retira trabalho que o Dono não pediu para retirar e também pode conflitar.

### 3. Mudança de dados

- **Funciona hoje:** o revert devolve o código. Não desfaz dado gravado ou migrado, post publicado nem mensagem enviada [9].
- **Falta:** um caminho de volta por mudança, como cópia anterior, migração inversa ou formato que o código antigo e o novo leiam. Não achei regra geral que exija isso.
- **Como saber:** perguntar antes de começar se a mudança altera ou apaga dado existente. Se sim e não houver volta ensaiada, tratar como `one-way`. O código da porta já tem o campo `muda_dado_gravado` [6], mas não achei o fluxo de revisão da Fábrica preenchendo esse campo; a documentação diz que essa porta está em construção.
- **Cuidado:** dados criados depois da entrega podem não caber no formato antigo. Restaurar a cópia anterior pode perdê-los.

### 4. Mudança de configuração

| Onde está | O revert devolve? | Observação |
|---|---|---|
| Arquivo do repo | sim | o Vigia busca a main a cada 120 s; a busca falha se houver edição local no mesmo arquivo [11] |
| Trava da Fábrica ou fluxo | sim, no texto | a PR de reversão também pede o `Sim do dono` [12] |
| Variável do GitHub (`FABRICA_*`) | não | é preciso guardar e repor o valor anterior |
| Segredo | não | o doc das chaves manda o Dono colar de novo [13] |
| Serviço em execução | não comprovado | o arquivo volta, mas não confirmei se cada serviço recarrega sozinho |

- **Falta:** registrar o valor anterior e o passo de volta do que fica fora do git.
- **Como saber:** se a configuração está só no repo, vale a regra do caso 1 ou 2. Se está fora, a volta automática exigiria valor anterior salvo e permissão para repô-lo.

## Como a Fábrica poderia saber antes de começar

São dois momentos. Isto é proposta; não achei esse fluxo hoje.

**Antes de seguir com a recomendada:**

1. Publica, gasta, mexe em segredo ou faz algo sem volta? Espera o Dono, como o mapa já manda. Altera ou apaga dado sem volta ensaiada? Também espera.
2. Muda configuração fora do repo? Só segue com o valor anterior salvo e permissão para repô-lo.
3. Muda só o repo? Segue e registra a Decisão, a opção escolhida, a PR e, depois da mescla, o commit de merge.
4. Tarefas que se apoiam nessa escolha ficam marcadas como dependentes da Decisão.

**Quando chega a resposta diferente:**

1. A entrega ainda não foi mesclada? Parar e refazer no ramo, sem reverter a main.
2. Já foi? Procurar entregas posteriores dependentes ou que toquem os mesmos arquivos.
3. Ensaiar o revert sem gravar na main. Pela documentação [2], a forma seria `git merge-tree --write-tree --merge-base=<merge> <main> <merge>^1`. É dedução minha e não foi executada.
4. Limpo, sem dependentes e com testes verdes: PR de reversão. Qualquer outra situação: entrega nova.

## Desfazer ou fazer uma nova que troca

| | Desfazer | Entrega nova que troca |
|---|---|---|
| Melhor quando | está isolada e o Dono quer voltar ao que era | há algo por cima, ou ele quer a outra opção |
| Resultado | volta ao estado anterior; a outra opção ainda precisa ser feita | vai direto à opção escolhida |
| Trabalho posterior | pode conflitar ou quebrar | pode ser adaptado junto |
| Esforço | pequeno se sair limpo | uma Tarefa completa |
| Risco principal | dependência sem teste | sobrar resto da opção antiga |
| Dados | não resolve | pode incluir a conversão, se o dado antigo ainda existir |
| Refazer depois | juntar o mesmo ramo não traz a mudança de volta; é preciso reverter o revert ou refazer [1][9] | não cria essa armadilha |

O mapa diz "desfaz e troca". Quando o Dono escolhe outra opção, uma única entrega nova pode cumprir as duas partes e evita deixar a main sem nenhuma das opções no intervalo.

## Termos vagos ou em conflito

- **Desfazer:** na página de Decisões é retirar a resposta; no cartão da PR é reverter a mudança. Neste texto é o segundo.
- **Entrega:** não está no glossário. Aqui é uma PR mesclada na main.
- **Fábrica:** usada no mapa e nos docs, mas ausente do glossário.
- **Feed de decisões:** ausente do glossário, que define Decisão e Mesa.
- **Antes de começar:** pode ser antes da Tarefa ou antes da reversão. Respondi aos dois.

## Limites

- **Documentação do GitHub não lida.** O acesso foi recusado. Não confirmei o que o botão Revert e o `gh pr revert` fazem com conflito, as permissões exigidas nem se a PR criada dispara os checks. A parte do GitHub pedida na issue fica incompleta.
- **#1149 lida pela entrega** no ramo `etapa/1149`, não pela página. Não vi os comentários dela.
- O ensaio da #1149 foi local, com suíte pequena. Os 60 merges são de 29 e 30/12/2026.
- Não consultei o valor atual das variáveis `FABRICA_*`.
- PerpetualMiner não foi examinado. Estas conclusões valem para o home-repo.
- "Não achei" se refere à busca no código e nos docs da main, não a uma prova de ausência.

## Fontes

1. https://git-scm.com/docs/git-revert
2. https://git-scm.com/docs/git-merge-tree
3. `gh pr revert --help`, gh 2.107.0
4. `scripts/crew_decisoes.py:374`
5. `scripts/crew_main_vermelha.py` e `scripts/fabrica/principal_quebrada.py`
6. `scripts/fabrica/porta.py`, `veto` em `scripts/freios/graves.py` e "Porta da Fábrica" em `docs/fabrica.md`
7. `scripts/fabrica/__main__.py:48`
8. `scripts/fabrica/passo.py:393`
9. `ETAPA.md` no ramo `etapa/1149`, commit `09759ccd`; origem: https://github.com/itsfromvinicius/home-repo/issues/1149
10. `scripts/fabrica/fila.py:187`
11. `scripts/crew_autopull.py`
12. `docs/agents/revisao-de-protegido.md` e `scripts/fabrica/rigor.py:22`
13. `docs/fabrica-chaves.md`, seção "Voltar atrás"
