# Home Repo

Sem a ferramenta Skill, “Call the Skill tool with X” significa ler .agents/skills/X/SKILL.md e seguir as instruções.

Distinga sugestões de exigências. Ao delegar ou retomar, preserve o resultado, os limites e a prova pelo link existente.

Só na conversa com o dono, não em robô da Fábrica nem worker: na primeira mensagem, rode `python scripts/crew.py mesa` e resuma onde paramos: decisões pendentes, o que roda e o que travou.

Prove nesta ordem:
1. `python -m unittest <módulos afetados>`. Suíte toda só no CI: `gh workflow run suite-a-pedido.yml --ref <branch>`.
2. `python scripts/freios/freios.py --tudo --sem-testes` (docs/freios.md).
3. `python -m scripts.mutar` só nas linhas alteradas (skill mutation-testing).

Quem dá o sim na mescla: docs/agents/revisao-de-protegido.md.

Preserve entradas públicas sem ciclos e teto de 20 mil bytes; acima disso não cresça. Veja CODING_STANDARDS.md. Tela: navegador real (docs/agents/agent-browser.md). Bug obscuro: diagnosing-bugs.

Antes de perguntar, wiki/index.md. Dados pessoais só fora do Git via scripts/pessoal.py e sincronizar. Post: docs/post-do-x.md. Outro repo ou delegação: docs/outros-repos.md. Documente no repo alvo (docs/agents/); assunto local ou transversal aqui, GLOSSARY.md. Tickets: docs/agents/issue-tracker.md. Skill nova só a pedido.

Lint, fronteiras e falhas comuns: entrada-original.md.
