# Revisão de PR com arquivo protegido

A revisão aceita qualquer arquivo. `dos_arquivos`, em `scripts/fabrica/porteiro.py`, só decide se o revisor pode corrigir. São protegidos: tudo fora de `scripts/` e `docs/`, instruções, freios, mutação, `docs/agents/` (salvo imagem) e link simbólico novo. Lista ilegível conta como protegida.

- O revisor lê, testa e escreve o parecer. O job que publica recusa a entrega se vier commit.
- Publicado o parecer, entra `agent:blocked`. Cabe ao chief conferir e retirar a etiqueta quando não restar achado. A mescla segue então as regras habituais, inclusive a prova dos arquivos graves.
- Com achado, o conserto automático continua recusando a própria Fábrica: quem corrige é uma pessoa ou o chief, no mesmo ramo, e pede `agent:review` de novo.
- Instruções, skills, `.claude/` e `.mcp.json` são copiados da principal por `abrir_revisao.sh`, que também fecha `.sandcastle/.env` e converte links novos em texto. Para ler a versão proposta, use `git show HEAD:<caminho>`.

**Limite.** O evento `pull_request` executa o YAML proposto. Alterar `agent-review.yml` permite, portanto, executar outro fluxo com acesso às chaves do repositório. Qualquer colaborador com escrita já tinha esse alcance: a recusa anterior ficava no mesmo YAML e não o limitava. Pendência: iniciar por `workflow_run` e restringir as chaves à principal.
