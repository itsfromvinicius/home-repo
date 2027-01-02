# Como uma PR sai do conflito

Parte do [Mapa da Fábrica](fabrica-mapa.md).

```mermaid
flowchart TB
  A["Outra PR entrou na main"]:::ok --> B{"As duas mexeram nas mesmas linhas?"}
  B -- "não" --> J["Nada a resolver"]:::ok
  B -- "sim" --> T["agent:update-branch na hora"]:::run
  T --> S{"São listas em que os dois só acrescentaram?"}
  S -- "sim" --> J2["Um script junta, sem LLM"]:::run --> V
  S -- "não" --> C["update-branch junta as duas versões (Opus 5.6)"]:::run
  C -- "juntou" --> X{"Código novo sem teste que o prove?"}
  X -- "não" --> V{"O commit anterior era CLEAN?"}
  X -- "sim, menos de duas revisões" --> R
  X -- "sim, já teve duas" --> N2["needs-a-human, sem 3ª revisão"]:::dono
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

O update-branch muda, cria, move ou apaga qualquer arquivo versionado que a junção exigir, inclusive `.github/`; menos `.git/`, segredos e fora do repositório. A PR lista o que mudou fora do conflito ([regra](agents/atualizacao-de-ramo.md)).

PR em conflito, da Fábrica ou de worker (`pi/*`), anda na primeira rodada (relógio da VPS: 10 min). O `agent:implement` junta a main antes de abrir a PR; no conflito, a mesma sessão resolve e testa (`juntar.py`) ou abre com o motivo e `agent:update-branch`.

Se a PR estava em `agent:blocked` por outro motivo que não o próprio conflito, o bloqueio volta depois da atualização, sem pedir review.
