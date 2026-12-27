# Outros repos e delegação

Antes de trabalhar em outro repo, rode `git pull` (o clone local fica atrás do GitHub) e leia o AGENTS.md dele. Os skills de um repo não carregam aqui: quando a tarefa pedir um, leia o `SKILL.md` dele em `.claude/skills/<nome>/` como arquivo e siga-o.

Para delegar a agentes, cada um no seu worktree: `python scripts/crew.py --help`. Os caminhos e remotes dos repos estão em `repos.json`. O chief e o vigia rodam na VPS (`CREW_CHIEF_AQUI=1`): sem `--host`, a Tarefa fica lá e, sem Folga, entra na Fila (`python scripts/crew.py fila`). PC e Mac são máquinas de trabalho: o vigia de cada uma empurra o estado para a VPS (`CREW_CHIEF_EM=vps`) e o board mostra os workers delas. `--host pc` ou `--host mac` só para prova que precisa da máquina; os comandos desses workers vão por ssh ao `crew.py` dela. A VPS se refaz do zero com `tr -d '\r' < scripts/vps-setup.sh | ssh vps bash -s`.
