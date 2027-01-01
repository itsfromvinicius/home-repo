# Quais checks do PerpetualMiner são reais e quais são burocracia?

Pesquisa do ticket [#1270](https://github.com/itsfromvinicius/home-repo/issues/1270), lida em 01/01/2027. Base: PerpetualMiner em [`7520e0d7`](https://github.com/itsfromvinicius/PerpetualMiner/tree/7520e0d7198dbe9a7c9a868a6d0bd180c8309291) e home-repo em `07a74c7b`. Nada foi alterado lá.

## Resposta curta

- **Provam o produto:** testes rápidos, complemento, e2e, Conexão real, emulador do Firestore e auditoria de dependências.
- **Cobram formulário:** `Registro da PR` e `Mapa de features`.
- **Misturam os dois:** `Regras de revisão` junta proteção de dados com regras de escrita, num check só.
- **Já resolvido:** o CodeScene saiu na [PR #1403](https://github.com/itsfromvinicius/PerpetualMiner/pull/1403). PRs antigas ainda mostram o vermelho dele.

## O que os números dizem

**As 60 PRs mais recentes** ([API de PRs](https://api.github.com/repos/itsfromvinicius/PerpetualMiner/pulls?state=open&per_page=100)):

- As 60 são rascunho. Pelo menos 11 dizem no título ou no corpo que trazem um teste que falha ou está vermelho.
- 52 não têm `Summary`, `Merge Danger`, `Door`, `Atenção`, `Política` nem a issue no formato pedido.
- `Registro da PR`: 46 reprovações confirmadas. Outras 14 PRs ficaram fora da amostra que a API devolveu. O ticket contou 54.
- `Regras de revisão`: 25 reprovações confirmadas. O ticket contou 26.
- `Testes`: 2 reprovações confirmadas. O ticket contou 3.

**Passos que falharam nas 25 reprovações de `Regras de revisão`** (uma PR pode ter mais de um):

| Passo | PRs |
|---|---|
| CodeScene (já removido) | 20, sendo 17 só por ele |
| Mapa de features | 4 (#1386, #1384, #1350, #1347) |
| Política do site | 2 (#1364, #1363) |
| `verificar.js` | 1 (#1389) |
| Limite de tamanho | 1 (#1326) |

Sem o CodeScene, sobrariam 8 das 25.

**Histórico de execuções em PR, pelo resultado final:**

| Workflow | Reprovou | Passou | Fonte |
|---|---|---|---|
| Registro da PR | 1.101 | 793 | [execuções](https://github.com/itsfromvinicius/PerpetualMiner/actions/workflows/registro-da-pr.yml) |
| Regras | 348 | 2.105 | [execuções](https://github.com/itsfromvinicius/PerpetualMiner/actions/workflows/regras.yml) |
| Testes | 118 | 1.613 | [execuções](https://github.com/itsfromvinicius/PerpetualMiner/actions/workflows/testes.yml) |

Dos 100 sucessos mais recentes do `Registro da PR`, 67 vieram de uma nova tentativa no mesmo commit. O código não mudou entre uma tentativa e outra.

## Tabela dos checks

“Obrigatório” vem da [proteção pública da main](https://api.github.com/repos/itsfromvinicius/PerpetualMiner/branches/main), que lista 19 checks. “Nenhum achado” quer dizer que não encontrei um caso confirmado, não que ele nunca existiu.

| Check | O que pega | Erro real que já pegou | Parou PR sem erro no produto | Proposta |
|---|---|---|---|---|
| **Registro da PR** (obrigatório) | Seções e campos do corpo, issue, parecer da revisão e frase de prova no SHA. [Não executa o produto](https://github.com/itsfromvinicius/PerpetualMiner/blob/7520e0d7198dbe9a7c9a868a6d0bd180c8309291/scripts/ci/registro-da-pr.js) | Nenhum achado | 46 das 60; 67 dos 100 últimos sucessos precisaram de nova tentativa | **Só avisa** no comum; **trava** no grave |
| **Testes rápidos** (obrigatório) | Node, ferramentas, motor e relato | Nenhum achado | Não medido: 3 falhas na amostra, causa não lida | **Trava** |
| **Complemento, Python 3.9 e 3.13** (obrigatório) | Conexão com o Anki nas duas versões | Nenhum achado. [Vermelho na #1287](https://github.com/itsfromvinicius/PerpetualMiner/actions/runs/51757461156), causa não lida | Não medido | **Trava** |
| **e2e, 12 fatias** (obrigatório) | Tela e dado guardado, com a extensão no Chromium | Provável: [e2e vermelho](https://github.com/itsfromvinicius/PerpetualMiner/actions/runs/41317069356) e, em seguida, [commit que tira do Painel parado um pedido a cada 15 s](https://github.com/itsfromvinicius/PerpetualMiner/commit/5aaa89d9c0c9978bdb20237c805960a54c2c8357) | Não medido. Já houve [teste em quarentena](https://github.com/itsfromvinicius/PerpetualMiner/pull/279) | **Trava** |
| **Testes ok** (não obrigatório) | Soma testes rápidos, complemento, e2e e emulador do Firestore | Nenhum próprio | 6 de 13 execuções vermelhas lidas tinham só ele. Combina com rascunho, em que ele [fica vermelho de propósito](https://github.com/itsfromvinicius/PerpetualMiner/blob/7520e0d7198dbe9a7c9a868a6d0bd180c8309291/docs/testes.md) | **Só avisa** em rascunho; **trava** em PR pronta |
| **Regras do Firestore, emulador** (não obrigatório) | Quem lê e grava dados de quem usa | Nenhum achado. Ao tirar a regra do dono do dado, [20 casos falham](https://github.com/itsfromvinicius/PerpetualMiner/issues/808) | Nenhum caso achado | **Trava** |
| **e2e com a Conexão real** (não obrigatório) | Extensão contra o servidor Python de verdade | Nenhum achado | Nenhum caso achado | **Trava** depois de medir a estabilidade |
| **Regras: `verificar.js`** (dentro de obrigatório) | 29 regras; divisão abaixo | Nenhum achado | 1 reprovação nas 25, causa não lida | **Dividir** |
| **Regras: lint do que mudou** | Erro de ESLint e de ruff nas linhas novas | Nenhum achado | 0 das 25 | **Trava**, numa cópia só |
| **Regras: limite de tamanho** | Arquivo acima de 20 mil bytes | Nenhum achado | 1 das 25 | **Sai** se o Freios da Fábrica cobrir |
| **Regras: auditoria** | Falha alta ou crítica em dependência nova, npm e pip | Nenhum achado | 0 das 25 | **Trava** |
| **Regras: Mapa de features** | Arquivo de tela mudou sem atualizar o mapa. [Uma frase no corpo basta para passar](https://github.com/itsfromvinicius/PerpetualMiner/blob/7520e0d7198dbe9a7c9a868a6d0bd180c8309291/.agents/skills/verify-perpetualminer/scripts/mapa-de-features.sh) | Nenhum achado | 4 das 25 | **Só avisa** |
| **Regras: Política do site** | Endereço de fora, permissão ou regra de dados nova | Nenhum confirmado. O alerta na #1364, um receptor de funil, é plausível | 2 das 25, sem erro confirmado | **Trava** e chama o Dono |
| **Regras: autoria** | Commit com e-mail que não é do Dono | Nenhum achado | 0 das 25 | **Só avisa**, ou aceitar o autor da Fábrica |
| **CodeScene** | Nota de código num serviço externo | Nenhum achado | 20 das 25 | **Já saiu** |
| **PR de versão refeita** (não obrigatório) | Pacote da Conexão diferente do que o comando gera | Nenhum achado | 0 das 25 | **Trava** só em PR de versão |
| **Linha de base refeita** (não obrigatório) | Arquivo de tetos editado à mão | Nenhum achado | 0 das 25 | **Só avisa** |
| **Fábrica / Freios** (obrigatório) | Freios centrais do home-repo | Nenhum erro natural confirmado. Reprovou em duas branches de ensaio, uma delas com [erro plantado](https://github.com/itsfromvinicius/PerpetualMiner/actions/runs/51841000494) | Não medido: 1 falha com causa não lida | **Trava** |
| **Fábrica / Auditoria** (obrigatório) | Dependência vulnerável | Nenhum erro natural. Reprovou na [branch de ensaio com dependência](https://github.com/itsfromvinicius/PerpetualMiner/actions/runs/51900791720) | Nenhum caso achado | **Trava** |
| **Segunda opinião** (não obrigatório) | Comparação de qualidade pelo Qlty | Nenhum achado | 0; não trava por desenho | **Só avisa** ou sai |
| **Noturna** (fora da PR) | Suíte inteira na main | Nenhum erro de produto confirmado. A [#1109](https://github.com/itsfromvinicius/PerpetualMiner/issues/1109) levou a um [conserto só de teste e tempos](https://github.com/itsfromvinicius/PerpetualMiner/pull/1111) | Não para PR | **Mantém**, avisando |

O workflow da Fábrica também falhou duas vezes porque [a versão chamada não foi encontrada](https://github.com/itsfromvinicius/PerpetualMiner/actions/runs/51952590493). É falha de ligação, não de produto.

### Como dividir as 29 regras do `verificar.js`

É julgamento meu, a partir do que [cada regra diz guardar](https://github.com/itsfromvinicius/PerpetualMiner/tree/7520e0d7198dbe9a7c9a868a6d0bd180c8309291/scripts/regras).

- **Travam (16):** `gravacao-de-frases`, `contrato-fechado`, `html-cru`, `idioma-solto`, `sem-segredo-novo`, `sem-dado-pessoal-novo`, `sem-binario-novo`, `sem-depuracao-nova`, `versoes-publicadas`, `testes-no-portao`, `teste-le-codigo`, `e2e-funcao-interna`, `e2e-estado-final`, `e2e-prazo-maior`, `relogio-fora-da-fixture`, `aprovacao-visual`.
- **Só avisam (13):** `tokens-veio`, `dialogo-nativo`, `texto-fora-da-voz`, `saude-do-codigo`, `limite-de-linhas`, `sem-comentario`, `sem-comentario-novo`, `indice-de-arquivos`, `link-de-doc`, `doc-datado`, `glossario-so-linguagem`, `linha-de-base-no-merge`, `sem-codescene-no-repositorio`.

`aprovacao-visual` fica entre as que travam porque [mudança de tela passa pelo Dono](https://github.com/itsfromvinicius/home-repo/issues/1136).

## Comparação com o home-repo

| Assunto | home-repo hoje | PerpetualMiner hoje |
|---|---|---|
| Checks exigidos | [Três](https://github.com/itsfromvinicius/home-repo/blob/07a74c7b5261df199a41b3da43d92b8af992d7c0/docs/fabrica.md): Freios, Auditoria e Registro | 19, um por fatia ou versão |
| Formulário no caso comum | [Vira aviso e o check passa](https://github.com/itsfromvinicius/home-repo/blob/07a74c7b5261df199a41b3da43d92b8af992d7c0/scripts/freios/registro_da_pr.py) | Reprova |
| Caso grave | Exige CLEAN e prova completa no SHA | Exige formulário, CLEAN e a frase de prova |
| `Door` ausente ou `one-way` | Reprova; `one-way` pede o sim do Dono | O campo precisa existir, mas o valor não muda o resultado |
| Testes | Um check agregado | O agregado existe, mas não é o exigido |
| CodeScene | Fora de uso | Fora desde 26/12 |
| Tamanho de arquivo | Ainda trava pelos Freios | Tem um passo próprio e chama os Freios da Fábrica |

**O formulário não sumiu no home-repo.** O `Registro da PR` continua obrigatório lá e ainda barra `Door` inválido, parecer com achado e caso grave sem prova.

**Não dá para copiar a lista de casos graves.** Ela cita caminhos do home-repo, como já registrou a pesquisa [#1134](https://github.com/itsfromvinicius/home-repo/issues/1134). No PerpetualMiner ela precisa cobrir dinheiro, login, dados de quem usa, permissões e publicação.

## O que a Fábrica consegue provar sozinha lá

| Meio | O que prova | Fonte |
|---|---|---|
| Navegador | Extensão no Chromium: telas, cliques, dado guardado e imagens de referência | [docs/testes.md](https://github.com/itsfromvinicius/PerpetualMiner/blob/7520e0d7198dbe9a7c9a868a6d0bd180c8309291/docs/testes.md) |
| Simuladores | Anki, Google, Gemini, ChatGPT, voz, pareamento e relatos, com falhas provocadas | [e2e/fakes](https://github.com/itsfromvinicius/PerpetualMiner/tree/7520e0d7198dbe9a7c9a868a6d0bd180c8309291/e2e/fakes) |
| Adaptador da Conexão | Extensão contra o servidor Python de verdade, fora do Anki | [conexao-real.md](https://github.com/itsfromvinicius/PerpetualMiner/blob/7520e0d7198dbe9a7c9a868a6d0bd180c8309291/.agents/skills/verify-perpetualminer/conexao-real.md) |
| Anki de teste | Complemento carrega e responde num Anki real, sem janela | mesma fonte |
| Emulador | Regras de acesso do Firestore no arquivo do repositório | docs/testes.md |

O método acha erro de verdade. O [texto de uma Frase gravado em outra](https://github.com/itsfromvinicius/PerpetualMiner/issues/1293) foi visto no Chromium, com a extensão real e serviços simulados. Ele estava na main, portanto os checks da época não o pegaram.

### O que falta

- **Serviços reais:** OpenAI, Gemini e login do Google. Os simuladores não provam que o serviço aceita o pedido.
- **Regras publicadas do Firestore:** o emulador prova o arquivo, não o que está no ar.
- **Mac e Windows:** abridor do Anki e início com o computador precisam dessas máquinas.
- **Ações do próprio Chrome:** menu de contexto, número no ícone, alarme da meia-noite e atualização são chamados por função, não por clique.
- **Qualidade do Cartão:** se a voz, a imagem e o texto ficaram bons depende de uma pessoa.
- **Lojas:** a publicação de verdade na Chrome Web Store e no AnkiWeb.

Os quatro primeiros itens vêm dos [limites declarados](https://github.com/itsfromvinicius/PerpetualMiner/blob/7520e0d7198dbe9a7c9a868a6d0bd180c8309291/.agents/skills/verify-perpetualminer/limites.md), de conexao-real.md e de docs/testes.md. Os dois últimos são conclusão minha.

## Ordem sugerida, se o Dono aprovar

1. `Registro da PR` com a regra do caso comum e uma lista de casos graves própria.
2. `Mapa de features` e as 13 regras de escrita passam a avisar.
3. Exigir `Testes ok` no lugar dos checks por fatia e versão. Ele já inclui o emulador do Firestore.
4. Medir a estabilidade da Conexão real e então incluí-la em `Testes ok`.
5. Tirar lint, tamanho e auditoria repetidos, depois de conferir a cobertura. A auditoria de lá também olha pacotes Python, e a da Fábrica roda `npm audit`.

## Limites desta pesquisa

- Os logs do Actions pedem login. Li resultado, job e passo, não a mensagem de erro.
- A API pública devolve até 100 execuções por página, e li só a primeira de cada resultado. Por isso a contagem por PR é menor que a do ticket.
- No caso do Painel parado, a ligação entre o vermelho e o conserto vem da ordem dos commits e do diff.
- Não rodei a suíte nem medi a frequência de testes instáveis.

## Termos vagos ou em conflito

- **Prova real:** no PerpetualMiner é uma seção com frase fixa no corpo da PR. No pedido do Dono, prova é navegar e simular. O glossário não define nenhum dos dois.
- **Registro da PR:** mesmo nome nos dois repos, regras diferentes.
- **Conexão real:** usa o servidor de verdade, mas OpenAI e Firestore são simulados e não há Anki.
- **Check, trava e aviso:** faltam no glossário. Aqui, “trava” impede a mescla e “só avisa” não impede.
- **Burocracia:** usei para check que só cobra texto declarado e não prova o produto.
