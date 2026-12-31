# Revisão de PR com arquivo protegido

A revisão aceita qualquer arquivo. `dos_arquivos`, em `scripts/fabrica/porteiro.py`, só decide se o revisor pode corrigir. São protegidos: tudo fora de `scripts/` e `docs/`, instruções, freios, mutação, `docs/agents/` (salvo imagem) e link simbólico novo. Lista ilegível conta como protegida.

- O revisor lê, testa e escreve o parecer. O job que publica recusa a entrega se vier commit.
- Publicado o parecer, entra `agent:blocked`. Cabe ao chief conferir e retirar a etiqueta quando não restar achado. A mescla segue então as regras habituais, inclusive a prova dos arquivos graves.
- Com achado aberto, retirar `agent:blocked` faz o laço pedir `agent:implement`:
  - em `DA_FABRICA` (`.github/`, `.sandcastle/`, `scripts/fabrica/` e o restante da lista em `porteiro.py`), ele recusa. Uma pessoa ou o chief corrige no mesmo ramo e pede `agent:review`;
  - nos demais protegidos, como `docs/agents/` e `scripts/mutar/`, um robô corrige, e o commit novo exige outra revisão.
- Instruções, skills, `.claude/` e `.mcp.json` são copiados da principal por `abrir_revisao.sh`, mesmo quando a proposta os apaga. Links novos viram texto.
- `.sandcastle/.env` não chega ao Claude: cada chamada para se ele for arquivo e repassa só as variáveis do agente (`without-env-file.ts`). Para ler a versão proposta, use `git show HEAD:<caminho>`.

**Limite.** O evento `pull_request` executa o YAML proposto. Alterar `agent-review.yml` permite, portanto, executar outro fluxo com acesso às chaves do repositório. Qualquer colaborador com escrita já tinha esse alcance: a recusa anterior ficava no mesmo YAML e não o limitava. Pendência: iniciar por `workflow_run` e restringir as chaves à principal.
