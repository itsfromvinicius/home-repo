## Para decidir

<!-- Até 800 caracteres nas dez linhas. Português simples, sem código.
Muda: efeito para quem usa. Blast Radius: comece por "pequeno" ou "grande"; depois, quem sofre e como.
Grande: gasta dinheiro, publica em nome do dono, apaga ou migra dado sem cópia que volte, ou expõe ou amplia acesso a segredo.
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

**Muda o produto:**

<!-- sim ou não, incluindo experiência do usuário. -->

**Categoria:**

Closes https://github.com/OWNER/REPO/issues/N

<!--
O check "Registro da PR" (.github/workflows/registro-da-pr.yml, scripts/freios/registro_da_pr.py) confere, no head exato da PR.
Door: declare two-way ou one-way. Se repetir um campo, use o mesmo valor. No pedido autorizado, só one-way com Blast Radius grande requer «Sim do dono» na revisão oficial deste head; fora dele, one-way ou Exige pessoa: sim. needs-a-human, agent:blocked e FINDINGS continuam barrando.
A automação só pede mescla após parecer CLEAN para o SHA da ponta. Em arquivo grave, até risco baixo requer prova desse SHA. Para adiá-la, veja o item 5.
Os itens abaixo são obrigatórios nos casos graves de scripts/freios/graves.py da base e avisos nos demais.
O que está em comentário de HTML, em bloco de código ou em citação (>) não conta.

1. Atenção: uma linha "Atenção: BAIXA", "Atenção: MÉDIA" ou "Atenção: ALTA" (o valor sozinho na linha).
   ALTA é obrigatória se a PR mexe em scripts/freios/, scripts/fabrica/, .githooks/, .github/, .sandcastle/, scripts/crew.py, .pi/, model_routing.json, repos.json,
   AGENTS.md, CLAUDE.md ou .agents/skills/ (CAMINHOS_SENSIVEIS em scripts/freios/registro_da_pr.py,
   somados aos de .github/caminhos-sensiveis.json da base, se o repo tiver), e exige a seção "Prova real" (item 5).

2. Categoria: uma linha "Categoria: <valor>", com um dos valores da lista em scripts/freios/categorias.json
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

5. Prova real, com atenção ALTA: a revisão CLEAN da Fábrica neste head já vale como prova (em PR que muda
   .github/workflows/ ou .github/actions/, só se ela rodou por workflow_dispatch na main). Sem ela, inclua a seção abaixo
   com o SHA inteiro do head. NÃO COBERTO e BLOQUEADA invalidam a seção.

   ## Prova real

   Head: <SHA inteiro do head>

   Se já rodou a prova real, escreva pelo menos 40 caracteres sobre o que rodou e o que apareceu.
   A frase PROVADO 100% REAL é opcional.

   Se algo só pode ser provado depois do merge, use no lugar da explicação estas linhas:
   Prova depois de entrar
   Provado agora: <o que rodou, o que apareceu e o que só pode ser provado depois do merge>
   Primeiro caso real: <qual será e como conferir>
   Como desfazer: <ação concreta>

   Com o pedido autorizado (docs/agents/revisao-de-protegido.md), entra sem o sim e a Fábrica confere depois:
   comente "Conferência: passou" ou "Conferência: falhou" na PR mesclada, ou some a linha "Como conferir: fluxo <arquivo.yml>".
   Sem o pedido autorizado, o merge é do Dono. Nos dois casos: revisão CLEAN neste head, checks verdes e interruptor desligado, se houver.

   python -m scripts.freios.registrar_na_pr prova --pr <número> --head <SHA> --cobertura total|depois --nota <arquivo> --publicar
   escreve a seção com o head lido no GitHub. Com depois, a nota traz as três linhas preenchidas.

O check confere o artefato e o SHA, não que a revisão ou a prova aconteceram.
-->
