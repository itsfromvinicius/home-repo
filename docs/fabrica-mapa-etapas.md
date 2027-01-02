# Mapa da Fábrica: etapas pedidas por etiqueta

Parte do [Mapa da Fábrica](fabrica-mapa.md).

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
