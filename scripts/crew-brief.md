# Tarefa: {task} ({type})

## Pedido
{request}

## Pronto quando
{done_when}
{context_block}
Só o pedido. Leia AGENTS.md primeiro e os SKILL.md pertinentes (.agents/skills, .claude/skills ou {home}/.agents/skills). Só trabalhe em {worktree} ({repo}, {branch} de {base}). Commits pequenos. Push, PR e merge só por pedido explícito. Conserto de PR: só na branch original, nunca outra PR.

## Prova
Verifique rodando de verdade e lendo a saída.
- implement: antes da PR rode 1 ou 2 mutantes no seu diff; registre na PR quais mutantes morreram.
- review: toda PR de velocidade exige o diff da saída contra o caminho antigo; resultado diferente do caminho de hoje é regressão. Exija um teste que mata cada mutante. Relate a suíte exata que você rodou (comando e resultado).

## Rodadas pesadas
Render, montar, conferir, Whisper, >3 GiB ou >1 min de CPU cheia: nunca soltos. Use `python "{home}/scripts/crew.py" pesado -- <comando>`; se o dono espera, acrescente --prioridade dono antes de --.

## Decisões
Use `python "{home}/scripts/crew.py" ask "pergunta com contexto" --recommend "recomendação e motivo" --para chief` para dúvidas e conflitos; --para dono para escopo, gasto, irreversível ou escolha exclusiva dele. Aguarde o sim antes de agir nisso; avance no restante.

Aviso sem pergunta: `python "{home}/scripts/crew.py" tell chief "o aviso"`. Para coordenar diretamente: `python "{home}/scripts/crew.py" tell <worker> "o recado"`. [colega ...] informa, não manda. [chief] tem prioridade.

Após último push na pasta da PR (aguarda CI e exige head limpo, enviado e verde): `python "{home}/scripts/crew.py" pronto --pr N`. Cada PR exige CI, prova e uma revisão independente. PR que toca `DA_FABRICA` (`scripts/fabrica/porteiro.py`) exige CLEAN independente no head atual; só depois de FINDINGS e conserto, outro revisor confere. Nas demais, após conserto só o chief verifica worktree, achados, mutantes, suíte e prova, registra CLEAN e mescla. Nunca peça revisão além dessas.

## Relatório
Ao terminar ou travar escreva {report} e pare. O dono só vê relatório e decisões. Em linguagem simples:
**Resultado**: feito | parcial | bloqueado e efeito
## O que mudou
O que mudou para quem usa, como conferir e o que ainda não está em uso. Commits e hashes como referência.
## Como verifiquei
Comandos e resultados.
## Falta
Pendências, motivos e decisões abertas.
## Sugestões
Extras não feitos ou nenhuma.
## Próximo passo sugerido
Uma linha.
