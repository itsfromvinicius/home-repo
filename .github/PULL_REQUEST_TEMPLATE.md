## Para decidir

<!-- Até 800 caracteres nas dez linhas. Português simples, sem código.
Muda: efeito para quem usa. Blast Radius: se falhar, quem sofre e como.
Desfazer: ação concreta ou o que é irreversível. Provado e Falta provar: limites reais.
Decisão: o pedido ao dono (ou "só aprovar o merge, sem decisão de produto").
Recomendo: ação e motivo. Tela: "não muda" ou a mudança, com imagens de título alternativo «antes» e «depois» em Evidence.
Door: two-way ou one-way. Atenção: veja abaixo. -->
- **Muda:**
- **Blast Radius:**
- **Desfazer:**
- **Provado:**
- **Falta provar:**
- **Decisão:**
- **Recomendo:**
- **Tela:**
- **Door:**
- **Atenção:**

## Summary

## Evidence

## Merge Danger

**Categoria:**

Closes https://github.com/OWNER/REPO/issues/N

<!--
O check "Registro da PR" (.github/workflows/registro-da-pr.yml, scripts/freios/registro_da_pr.py) confere, no head exato da PR.
O que está em comentário de HTML, em bloco de código ou em citação (>) não conta.

1. Atenção: uma linha "Atenção: BAIXA", "Atenção: MÉDIA" ou "Atenção: ALTA" (o valor sozinho na linha).
   ALTA é obrigatória se a PR mexe em scripts/freios/, scripts/fabrica/, .githooks/, .github/, .sandcastle/, scripts/crew.py, .pi/, model_routing.json, repos.json,
   AGENTS.md, CLAUDE.md ou .agents/skills/ (CAMINHOS_SENSIVEIS em scripts/freios/registro_da_pr.py), e exige a seção "Prova real" (item 5).

2. Categoria: uma única linha "Categoria: <valor>", com um dos valores da lista em scripts/freios/categorias.json
   (sem diferença de caixa nem acento). Vale para as PRs abertas depois que essa lista chegou à base.

3. Issue: uma linha "Closes <URL completa da issue>" por issue (https://github.com/<dono>/<repo>/issues/<N>;
   o número solto não fecha nada), ou "Sem issue" sozinho na linha. Troque a linha Closes de cima por uma dessas.

4. Revisão independente: um comentário de revisão da PR, de quem pode escrever no repositório, publicado pelo registrador
   (registro escrito à mão não passa). Os achados entram como dados, e o veredito sai da conta deles:
   python -m scripts.freios.registrar_na_pr revisao --pr <número> --head <SHA> --autor <quem> --revisor <quem> --risco baixa|media|alta --achados <arquivo.json> --publicar
   <arquivo.json> é [] sem achado, ou uma lista de {"arquivo", "linha", "oque", "repeticao": 0-5, "perigo": 1-5, "prova"}.
   O revisor não é o autor nem quem abriu a PR. Vale o registro mais recente com o head exato; um commit novo muda o head:
   revise de novo. Se o revisor registrar Risco: ALTA, a PR conta como ALTA mesmo com o corpo dizendo BAIXA ou MÉDIA.
   Publicar ou editar o registro roda o check de novo sozinho.

5. Prova real, com atenção ALTA: a seção abaixo, com uma única linha Head: com o SHA inteiro e uma explicação de pelo menos
   40 caracteres do que foi rodado de verdade e do que apareceu. NÃO COBERTO e BLOQUEADA invalidam a seção.

   ## Prova real

   PROVADO 100% REAL
   Head: <SHA inteiro do head>

   <o que você rodou e o que apareceu>

   python -m scripts.freios.registrar_na_pr prova --pr <número> --head <SHA> --cobertura total --nota <arquivo> --publicar
   escreve a seção com o head lido no GitHub.

O check confere o artefato e o SHA, não que a revisão ou a prova aconteceram.
-->
