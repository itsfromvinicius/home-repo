# Mapa da Fábrica

O caminho da issue até a main, como o código faz hoje. Quem muda o caminho muda o desenho na mesma PR; `scripts/fabrica/test_mapa.py` confere etiquetas, fluxos e modelos.

Caixa com o nome de um modelo usa LLM. **Caixa sem nome de modelo é código.** O código só define o esforço no explore (`low`); nas outras etapas vale o padrão do Claude Code, ainda não confirmado.

Cores: verde deu certo, amarelo trabalhando, azul esperando sozinha, vermelho parada (chief resolve), roxo parada (o dono decide).

## 1. Do pedido até a main

### 1A. Da issue até a PR aberta

```mermaid
flowchart TB
  A["Issue recebe agent:implement"]:::run --> B{"Tem vaga?"}
  B -- "não" --> Q["Fila: agent:queued"]:::wait
  Q -- "abriu vaga" --> C
  B -- "sim" --> C["implement escreve teste e código (Sonnet 5.6)"]:::run
  C --> K{"Commit passa nos checks?"}
  K -- "não" --> C
  K -- "sim" --> U["Mutação das linhas mudadas"]:::run
  U --> D["PR aberta com agent:review"]:::ok
  classDef ok fill:#8fd3a8,stroke:#1f7a43,color:#111
  classDef run fill:#ffe08a,stroke:#a86f00,color:#111
  classDef wait fill:#bcd7f5,stroke:#2f6fb0,color:#111
  classDef stop fill:#f5aaa0,stroke:#b03a2e,color:#111
  classDef dono fill:#d0bcf7,stroke:#6941c6,color:#111
```

### 1B. Da PR aberta até ficar sem achado

```mermaid
flowchart TB
  D["PR aberta com agent:review"]:::ok --> E["review lê e conserta o que consegue (Opus 5.6)"]:::run
  E --> V{"Sobrou achado?"}
  V -- "não" --> P{"O revisor consertou algo sério?"}
  P -- "não: CLEAN, com os commits dele no registro" --> G["Vai para a porta da main"]:::ok
  P -- "sim: sem registro" --> R["2ª e última review (Opus 5.6)"]:::run
  V -- "sim" --> F["implement-pr conserta com teste (Sonnet 5.6)"]:::run
  F --> S{"Revisor consertou algo sério, ou falta o fecho ou a prova?"}
  S -- "não" --> G
  S -- "sim" --> R
  R --> W{"Sobrou achado?"}
  W -- "não" --> T{"Conserto de código do revisor tem teste que falha sem ele?"}
  T -- "não" --> C["agent:blocked: chief completa o teste"]:::stop
  T -- "sim, ou só mudou texto ou teste: CLEAN, com os commits do revisor no registro" --> G
  W -- "sim" --> F2["2º e último conserto do implement-pr, sem nova leitura (Sonnet 5.6)"]:::run
  F2 -- "fechou com a prova pedida" --> G
  F2 -- "falta a prova ou o fecho, ou o revisor deixou código sem teste" --> C
  classDef ok fill:#8fd3a8,stroke:#1f7a43,color:#111
  classDef run fill:#ffe08a,stroke:#a86f00,color:#111
  classDef wait fill:#bcd7f5,stroke:#2f6fb0,color:#111
  classDef stop fill:#f5aaa0,stroke:#b03a2e,color:#111
  classDef dono fill:#d0bcf7,stroke:#6941c6,color:#111
```

O conserto do próprio revisor vale, também em arquivo grave ou da Fábrica. Sério é o código quem decide (`ultima_revisao.caso_serio`): ele consertou achado de Perigo 5, mudou código sem teste que falhe sem o conserto, ou não disse o Perigo de um commit.

Não há terceira review. A porta continua pedindo o sim do dono (`needs-a-human`) quando a PR muda trava ou instrução dos agentes.

### 1C. Da porta até a main

```mermaid
flowchart TB
  A["Porta da main"]:::ok --> B{"Conflito com a main?"}
  B -- "sim" --> C["Ver o quadro 4"]:::wait
  B -- "não" --> D{"Checks"}
  D -- "vermelho por causa da PR" --> F["implement-pr (Sonnet 5.6)"]:::run
  D -- "verdes" --> E{"Que arquivo muda?"}
  E -- "comum" --> M["Mesclada"]:::ok
  E -- "perigoso, sem prova" --> Q["review escreve o teste e conserta o defeito (Opus 5.6)"]:::run
  Q --> Z
  Q -- "não conseguiu" --> R["implement-pr escreve só teste (Sonnet 5.6)"]:::run
  R --> Z{"Script: falha sem a mudança e passa com ela?"}
  Z -- "sim: a prova do commit guarda comando e resultados" --> M
  Z -- "não: volta com a saída, no teto de 2 consertos" --> R
  Z -- "teto gasto" --> X["agent:blocked com o motivo"]:::stop
  E -- "perigoso e muda workflow, sem prova" --> Y["agent:blocked: chief registra a prova"]:::stop
  E -- "trava, workflow, configuração ou instrução dos agentes, sem o sim" --> N["needs-a-human"]:::dono
  E -- "perigoso, só falta o sim para adiar a prova" --> N
  N -- "o dono diz sim" --> S["crew.py sim grava o Sim do dono no registro deste commit"]:::dono
  S --> T["A Fábrica retira a etiqueta"]:::ok
  T --> G{"Checks verdes?"}
  G -- "sim" --> M
  G -- "ainda não" --> W["Espera os checks"]:::wait
  W --> G
  classDef ok fill:#8fd3a8,stroke:#1f7a43,color:#111
  classDef run fill:#ffe08a,stroke:#a86f00,color:#111
  classDef wait fill:#bcd7f5,stroke:#2f6fb0,color:#111
  classDef stop fill:#f5aaa0,stroke:#b03a2e,color:#111
  classDef dono fill:#d0bcf7,stroke:#6941c6,color:#111
```

Falta de prova não abre review. Quem revisa escreve o teste na mesma revisão e conserta o defeito que ele revelar. Se não conseguir, o implement-pr tenta, mexendo só em arquivos de teste (`scripts/**/test_*.py`); qualquer outro arquivo não é publicado. Nos dois casos um script mede: o teste falha por asserção sem a mudança e passa com ela (`scripts/fabrica/prova_pedida.py`). O teste entra na suíte de todas as PRs.

Prova que só cabe depois do merge, em arquivo perigoso, pede o sim. Se é só isso que falta, o comentário leva a pergunta e o que ainda falta provar ao dono. Se o mesmo sim também libera uma trava, o comentário diz o que muda nela. Com check de código vermelho ou cancelado, registro incompleto, achado ou prova ausente em PR que muda workflow, a PR fica com o chief; nas outras, a prova ausente vai ao implement-pr.

O sim vale para um commit. Ponta com conteúdo novo pede outro. Junção da `main` sem conflito mantém o sim, o parecer e a prova (`scripts/freios/sim_herdado.py`). Etiqueta ou comentário não valem como sim.

### 1D. Quem espera uma issue

```mermaid
flowchart TB
  B["Outro item depende desta issue, na fila ou na espera por conserto"]:::wait --> F{"A issue fechou?"}
  F -- "sim" --> S["Segue o caminho de sempre"]:::ok
  F -- "não" --> P{"PR da própria Fábrica desta issue na main?"}
  P -- "não" --> W["Continua esperando"]:::wait
  P -- "sim" --> C{"Issue ainda aberta: a PR mais recente declara Entrega: falta só a prova, sem reabertura depois?"}
  C -- "sim" --> L["Quem depende é liberado"]:::ok
  C -- "não, ou na dúvida" --> M["Continua esperando, com o motivo escrito na issue que espera"]:::wait
  classDef ok fill:#8fd3a8,stroke:#1f7a43,color:#111
  classDef wait fill:#bcd7f5,stroke:#2f6fb0,color:#111
```

Com `falta só a prova` e a linha `Primeiro caso real` na PR, ela sai com `Closes` e a issue fecha ao entrar na main; a prova que falta fica escrita na PR. `Entrega: parcial` é só para o que falta construir: a PR sai com `Refs`. Se a revisão ou o conserto mudarem a declaração, o fim da execução reescreve o vínculo (`entrega.revincular`). Sem o vínculo, quem lê o campo é `scripts/fabrica/liberacao.py`. `Entrega: parcial`, campo ausente ou dois valores não liberam. As dependências da spec continuam conferidas contra o plano, e quem dá o sim na mescla não muda.

## 2. Quando uma execução falha

A própria execução lê a causa no fim e já dá o próximo passo (`scripts/fabrica/na_hora.py`). Com `FABRICA_DESTRAVA` desligada ou só comentando, toda falha vira `agent:blocked`.

Quando o primeiro job (`liberar`) do implement, implement-pr, review ou update-branch falha ou é cancelado, antes ou depois de trocar a etiqueta, o job `finish` (no update-branch, o job `partida`) roda `scripts/fabrica/partida.py`, que põe `agent:in-progress` e passa pela mesma leitura. Não mexe se o pedido foi refeito depois desta execução. A falha só no job `chaves` fica fora.

Execução cancelada repete uma vez; a segunda segue o quadro 2C. Se um commit mais novo a substituiu, é ignorada: a reserva sai e nada repete. No update-branch, cancelamento depois da reserva também vai para o job `partida`. A repetição dele devolve `agent:update-branch`, e a varredura do `agent-promote-behind` (a cada 30 min) o dispara se `FABRICA_ATUALIZA` for `tudo`; em `limpas`, ela só junta o que não tem conflito.

### 2A. A issue no implement

```mermaid
flowchart TB
  I["implement terminou (Sonnet 5.6)"]:::run --> R{"Como terminou?"}
  R -- "fez commit" --> P["Abre a PR"]:::ok
  R -- "a main já tem o conserto" --> T["Testa na main e fecha a issue"]:::ok
  R -- "rede, tempo, máquina ou cancelamento" --> V["agent:queued, com hora se precisar"]:::wait
  R -- "cota do modelo" --> V
  R -- "sem commit" --> M{"O campo Sem commit se confirma?"}
  M -- "outra PR" --> E["Sai da vaga e espera a PR"]:::wait
  E -- "entrou" --> V
  E -- "fechou sem entrar" --> L
  L -- "o código está em outra PR aberta" --> E
  M -- "pasta só para leitura: abre conserto" --> V
  M -- "falta decisão" --> N
  M -- "sem campo ou não se confirma" --> L["agent:in-progress: destrava diagnostica (Opus 5.6)"]:::run
  R -- "decisão do dono" --> N["needs-a-human"]:::dono
  R -- "mudou fluxo que escreve num ramo" --> F["needs-a-human: trabalho guardado, comentário com o diff dos fluxos"]:::dono
  F -- "crew.py sim publica o mesmo commit" --> P
  R -- "mesma falha de novo, erro da Fábrica ou causa desconhecida" --> X["Ver o quadro 2C"]:::wait
  R -- "limite ou impedimento" --> C["agent:blocked: chief"]:::stop
  V -- "chegou a hora e há vaga" --> I
  L -- "dá para retomar" --> V
  L -- "já resolvido, com prova" --> H["Chief confere e fecha a issue"]:::ok
  L -- "é decisão do dono" --> N
  L -- "sem saída, ou sem resposta em 6 h" --> C
  classDef ok fill:#8fd3a8,stroke:#1f7a43,color:#111
  classDef run fill:#ffe08a,stroke:#a86f00,color:#111
  classDef wait fill:#bcd7f5,stroke:#2f6fb0,color:#111
  classDef stop fill:#f5aaa0,stroke:#b03a2e,color:#111
  classDef dono fill:#d0bcf7,stroke:#6941c6,color:#111
```

### 2B. A PR na review ou no implement-pr

```mermaid
flowchart TB
  B["A execução falhou"]:::wait --> D{"O job final lê a causa"}
  D -- "rede, tempo, máquina ou cancelamento" --> R["Repete uma vez; agent:queued se precisar esperar"]:::wait
  D -- "cancelada e com commit mais novo" --> O["Ignorada: solta a reserva"]:::ok
  D -- "cota do modelo" --> R
  D -- "a branch ficou para trás" --> U["Atualiza a branch"]:::wait
  R --> V["review de novo (Opus 5.6) ou implement-pr de novo (Sonnet 5.6)"]:::run
  U --> V
  D -- "decisão do dono" --> N["needs-a-human"]:::dono
  D -- "a review ou o implement-pr mudou fluxo que escreve num ramo" --> F["needs-a-human: trabalho guardado, comentário com o diff dos fluxos"]:::dono
  F -- "crew.py sim atualiza o ramo com o mesmo commit" --> V
  D -- "mesma falha de novo, erro da Fábrica ou causa desconhecida" --> X["Ver o quadro 2C"]:::wait
  D -- "limite, impedimento ou o próprio leitor falhou" --> C["agent:blocked: chief"]:::stop
  classDef ok fill:#8fd3a8,stroke:#1f7a43,color:#111
  classDef run fill:#ffe08a,stroke:#a86f00,color:#111
  classDef wait fill:#bcd7f5,stroke:#2f6fb0,color:#111
  classDef stop fill:#f5aaa0,stroke:#b03a2e,color:#111
  classDef dono fill:#d0bcf7,stroke:#6941c6,color:#111
```

A entrega recusada por fluxo não é falha: não gasta diagnóstico, não conta tentativa nem recebe `agent:blocked` (`scripts/fabrica/espera_fluxo.py`). Vale também para os consertos da review; em PR em rascunho, ela segue para `agent:blocked`. O sim vale para o SHA do comentário e só publica; a mescla pede o dela. Artefato vencido, ramo da PR que andou, worker, chefe de frente ou Actions recusam o comando.

### 2C. Erro novo: investigação e conserto direto

```mermaid
flowchart TB
  A["Causa desconhecida, mesma falha pela 2ª vez ou erro da Fábrica"]:::wait --> P{"Falhou no próprio conserto?"}
  M["Teste quebrado na main: abre uma issue de parada"]:::wait --> J
  P -- "sim" --> C["agent:blocked: chief"]:::stop
  P -- "não" --> J{"Essa chave já tem conserto?"}
  J -- "sim, aberto" --> E["só fabrica:espera-conserto, com o número do conserto"]:::wait
  J -- "sim, entrou na main, e este item esperou por ele" --> O["needs-a-human: o dono é chamado com a causa"]:::dono
  J -- "sim, fechado, e este item não esperou por ele" --> C
  J -- "não" --> L["agent:in-progress: destrava compara os logs e reproduz (Opus 5.6)"]:::run
  L -- "não reproduziu, a main já corrigiu, ou sem resposta em 6 h" --> C
  L -- "check, regra, conserto ou caminho novo" --> N["Issue nova com agent:implement"]:::ok
  L -- "problema maior" --> G["Issue nova com o tamanho: chief"]:::stop
  L -- "decisão do dono" --> D["needs-a-human com a pergunta"]:::dono
  N --> E
  G --> E
  E -- "a PR do conserto entrou na main" --> V["Volta à fila ou à etapa da PR e segue o caminho normal"]:::ok
  E -- "o conserto fechou sem entrar" --> L
  V -- "a mesma falha de novo" --> O
  classDef ok fill:#8fd3a8,stroke:#1f7a43,color:#111
  classDef run fill:#ffe08a,stroke:#a86f00,color:#111
  classDef wait fill:#bcd7f5,stroke:#2f6fb0,color:#111
  classDef stop fill:#f5aaa0,stroke:#b03a2e,color:#111
  classDef dono fill:#d0bcf7,stroke:#6941c6,color:#111
```

Quem parou espera o conserto sozinho, sem ocupar vaga, só com `fabrica:espera-conserto`: `agent:in-progress` volta quando um robô volta a trabalhar nele. Pedido repetido da mesma etapa, no mesmo commit, é retirado pela execução viva, que segue até publicar; PR que ficou com `agent:in-progress` e o pedido sem execução viva é pedida de novo pela varredura. A varredura do `agent-destrava` (a cada 10 minutos) olha o conserto: só conta como entrado o que uma PR mesclada na main fechou, ou a issue fechada como concluída que tem PR da Fábrica mesclada na main, mesmo com `Refs`; fechado de outro jeito devolve o item ao diagnóstico. O conserto ainda aberto em que falta só a prova (quadro 1D) também conta como entrado: ninguém volta a esperar por ele, e a main que quebra de novo abre outra parada. A parada da main não volta à fila: ela é fechada quando o conserto entra. Se alguém mover o item, a espera acaba. O conserto leva a etiqueta `fabrica:conserto`, e a parada da main, `fabrica:main-quebrada`.

## 3. Etapas pedidas por etiqueta

```mermaid
flowchart TB
  E["agent:explore"]:::run --> X["explore mapeia o pedido (Sonnet 5.6, esforço low)"]:::run
  G["agent:triage"]:::run --> H["triage separa o pedido (Opus 5.6)"]:::run
  R["agent:research"]:::run --> Y["research pesquisa (Opus 5.6)"]:::run
  P["agent:prototype"]:::run --> I["prototype monta o protótipo (Opus 5.6)"]:::run
  B["agent:benchmark"]:::run --> J["benchmark mede (Opus 5.6)"]:::run
  S["agent:spec"]:::run --> Z["spec redige (Opus 5.6)"]:::run
  T["agent:implement-spec"]:::run --> W["tickets divide o documento ou a issue comum em tarefas (Opus 5.6)"]:::run
  classDef ok fill:#8fd3a8,stroke:#1f7a43,color:#111
  classDef run fill:#ffe08a,stroke:#a86f00,color:#111
  classDef wait fill:#bcd7f5,stroke:#2f6fb0,color:#111
  classDef stop fill:#f5aaa0,stroke:#b03a2e,color:#111
  classDef dono fill:#d0bcf7,stroke:#6941c6,color:#111
```

As etiquetas explore, triage, research, prototype e benchmark entram por um fluxo só, o `agent-etiqueta`. Outra etiqueta não inicia etapa. Spec e implement-spec continuam em fluxos próprios: cada uma tem permissões e fila por issue próprias, e o fluxo único teria de somar as permissões de todas.

`agent:implement-spec` aceita a spec nascida de um mapa e a issue comum do dono ou da conta da Fábrica, com pedido e critérios de pronto. Nos dois casos o dono confirma a versão antes. Na issue comum, se falta decisão, a Fábrica pergunta nela e põe `needs-a-human`. Ver [a divisão](agents/divisao-da-spec.md).

Sem cota do modelo, a etapa espera em `agent:explore-queued`, `agent:triage-queued`, `agent:research-queued`, `agent:prototype-queued` ou `agent:benchmark-queued`. Se falhar por outro motivo, fica `agent:blocked` para o chief.

## 4. Como uma PR sai do conflito

```mermaid
flowchart TB
  A["Outra PR entrou na main"]:::ok --> B{"As duas mexeram nas mesmas linhas?"}
  B -- "não" --> J["Nada a resolver"]:::ok
  B -- "sim" --> T["agent:update-branch na hora"]:::run
  T --> S{"São listas em que os dois só acrescentaram?"}
  S -- "sim" --> J2["Um script junta, sem LLM"]:::run --> V
  S -- "não" --> C["update-branch junta as duas versões (Opus 5.6)"]:::run
  C -- "juntou" --> X{"Ajustou arquivo sem conflito?"}
  X -- "não" --> V{"O commit anterior era CLEAN?"}
  X -- "sim" --> R
  V -- "sim" --> M["Segue para a main, só com os checks e o sim em trava"]:::ok
  V -- "não" --> R["review do novo commit (Opus 5.6)"]:::run --> M
  M -- "check vermelho" --> F["agent:implement"]:::run
  C -- "regras opostas de produto" --> N["needs-a-human, com uma pergunta"]:::dono
  C -- "não conseguiu" --> D["O diagnóstico lê a execução"]:::run
  D -- "não resolveu" --> K["agent:blocked, com o motivo escrito"]:::stop
  classDef ok fill:#8fd3a8,stroke:#1f7a43,color:#111
  classDef run fill:#ffe08a,stroke:#a86f00,color:#111
  classDef wait fill:#bcd7f5,stroke:#2f6fb0,color:#111
  classDef stop fill:#f5aaa0,stroke:#b03a2e,color:#111
  classDef dono fill:#d0bcf7,stroke:#6941c6,color:#111
```

O update-branch também ajusta, sem marcador, arquivo da própria PR que a junção quebrou; aí o commit novo passa por review.

PR em conflito anda na primeira rodada do atualizador, sem esperar o último commit esfriar, venha o ramo da Fábrica ou de um worker. Antes de abrir a PR, o `agent:implement` junta a main ao ramo; havendo conflito, o ramo sobe como está e o atualizador cuida dele.

PR que muda `.github` anda igual. O publicador exige que a `.github` do resultado seja a que o git produz sozinho ao juntar o head publicado da PR com a main, então o agente não acrescenta nada nela. Se a PR não mexe em `.github`, a pasta tem de ficar idêntica à da main. Conflito dentro de `.github` para em `agent:blocked`, com o nome do arquivo no motivo.

Se a PR estava em `agent:blocked` por outro motivo que não o próprio conflito, o bloqueio volta depois da atualização, sem pedir review.

### 1E. O `needs-a-human` na tela do dono

```mermaid
flowchart TB
  N["Issue ou PR aberta com needs-a-human"]:::dono --> Q{"O que espera?"}
  Q -- "sim de mescla ou de publicar fluxo" --> T["Decisão no celular"]:::dono
  Q -- "pergunta de produto ou protótipo, com bloco válido" --> T
  Q -- "outro caso" --> C["Vai ao chief, com o motivo"]:::stop
  T -- "resposta do dono" --> A["crew_destrava aplica no GitHub"]:::run
  A -- "Não entra" --> P["Fica parada e o chief é avisado"]:::stop
  A -- "sim, opção ou escolha" --> D["Fábrica destravada"]:::ok
  classDef ok fill:#8fd3a8,stroke:#1f7a43,color:#111
  classDef run fill:#ffe08a,stroke:#a86f00,color:#111
  classDef stop fill:#f5aaa0,stroke:#b03a2e,color:#111
  classDef dono fill:#d0bcf7,stroke:#6941c6,color:#111
```

Quem roda é o servidor de Decisões ([decisoes.md](decisoes.md#paradas-da-fábrica)), não um fluxo do Actions.

## 5. A máquina de estados da PR

Cada caixa é uma etiqueta ou a falta dela.

```mermaid
flowchart TB
  A["PR aberta"]:::ok --> R["agent:review"]:::run
  R --> I["agent:in-progress"]:::run
  I -- "sobrou achado" --> F["agent:implement"]:::run
  F --> I
  I -- "sem achado" --> L["sem etiqueta, esperando os checks"]:::wait
  I -- "falha que passa sozinha" --> Q["agent:queued"]:::wait
  Q -- "chegou a hora" --> R
  Q -- "chegou a hora" --> F
  I -- "sem saída" --> B["agent:blocked"]:::stop
  I -- "decisão do dono" --> N["needs-a-human"]:::dono
  L -- "check vermelho" --> F
  L -- "conflito" --> U["agent:update-branch"]:::run
  U -- "resolvido" --> R
  U -- "resolvido sobre CLEAN" --> L
  U -- "não conseguiu: o diagnóstico lê" --> I
  U -- "regras opostas de produto" --> N
  L -- "falta o sim" --> N
  L -- "tudo certo" --> M["Mesclada"]:::ok
  N -- "sim" --> M
  classDef ok fill:#8fd3a8,stroke:#1f7a43,color:#111
  classDef run fill:#ffe08a,stroke:#a86f00,color:#111
  classDef wait fill:#bcd7f5,stroke:#2f6fb0,color:#111
  classDef stop fill:#f5aaa0,stroke:#b03a2e,color:#111
  classDef dono fill:#d0bcf7,stroke:#6941c6,color:#111
```

## Fluxos

| Fluxo | O que faz | Quem faz |
|---|---|---|
| `agent-implement` | Escreve o código da issue | Sonnet 5.6 |
| `agent-review` | Revisa a PR | Opus 5.6 |
| `agent-implement-pr` | Conserta a PR | Sonnet 5.6 |
| `agent-update-branch` | Resolve o conflito | Opus 5.6 |
| `agent-destrava` | Diagnostica o sem commit e o erro novo, abre o conserto e retoma quem esperava | Opus 5.6 no diagnóstico; o resto é código |
| `agent-etapa` | Miolo comum das etapas por etiqueta | Sonnet 5.6 (esforço low) no explore, Opus 5.6 nas outras |
| `agent-etiqueta` | Recebe a etiqueta da issue e chama o `agent-etapa` | código |
| `agent-spec` | Redige a spec | Opus 5.6 |
| `agent-tickets` | Divide a spec ou a issue comum em tickets | Opus 5.6 |
| `agent-loop` | Decide o próximo passo da PR | código |
| `agent-sino` | Avisa o `agent-loop` de que a PR mudou, sem chave nem permissão | código |
| `agent-chaves` | Confere onde as chaves moram antes de abrir a pasta de workflows | código |
| `agent-promote-behind` | Atualiza PR atrasada e pede o conflito | código |
| `agent-promote-queued` | Promove a fila quando abre vaga | código |
