# Outros repos e delegação

## Repos e máquinas

Antes de trabalhar em outro repo, rode `git pull` (o clone local fica atrás do GitHub) e leia o AGENTS.md dele. Os skills de um repo não carregam aqui: quando a tarefa pedir um, leia o `SKILL.md` dele em `.claude/skills/<nome>/` como arquivo e siga-o.

Para delegar a agentes, cada um no seu worktree: `python scripts/crew.py --help`. Os caminhos e remotes dos repos estão em `repos.json`. Cada repo pode declarar os [caminhos sensíveis](agents/caminhos-sensiveis.md) dele. O chief e o vigia rodam na VPS (`CREW_CHIEF_AQUI=1`): sem `--host`, a Tarefa fica lá e, sem Folga, entra na Fila (`python scripts/crew.py fila`). PC e Mac são máquinas de trabalho: o vigia de cada uma empurra o estado para a VPS (`CREW_CHIEF_EM=vps`) e o board mostra os workers delas. `--host pc` ou `--host mac` só para prova que precisa da máquina; os comandos desses workers vão por ssh ao `crew.py` dela. A VPS se refaz do zero com `tr -d '\r' < scripts/vps-setup.sh | ssh vps bash -s`.

## Unitários curtos de revisão na VPS

A via nasce desligada. Depois de atualizar a cópia principal, deixe os pedidos antigos terminarem sozinhos. Não apague nem reescreva fichas. Com a prova de transição aprovada e autorização do chief, confira que toda ficha pesada viva em `_pesado/` tem `aceita_leve: true`. Só então o responsável cria `leve-v1.ok` na pasta do estado compartilhado. O comando confere de novo as fichas. Se uma sonda antiga chegar depois, uma ficha de espera com prioridade máxima fica à frente dela até a leve sair. Para desligar, retire só `leve-v1.ok` e aguarde a execução atual terminar antes de voltar a versão.

Na raiz da worktree do home-repo, use `python ~/home-repo/scripts/crew.py leve scripts.test_crew_log.CustoTest`. O comando da cópia principal compartilha a Fila entre worktrees. Aceita um módulo da lista `UNITARIOS` de `scripts/crew_leve.py`, uma classe ou um método dele. A lista é para testes de confiança que rodam em um processo, sem rede, navegador, integração nem mutação. Não é isolamento de segredos.

Roda um de cada vez, sem coleta, post ou rodada pesada em curso. Antes de cada partida exige 2304 MiB disponíveis (256 MiB do teste e 2 GiB de folga). Limites: meio núcleo e 45 s. Se falhar, o alvo, a pasta e a saída numérica ficam em `state/crew/_log/leve.jsonl`; não há repetição automática. Se passar do limite, use o Actions ou `crew.py pesado -- python -m unittest -f <alvo>`. Para voltar, pare de chamar `leve`: nada é redirecionado sozinho e a unidade temporária termina com o teste.
