# Autorizar um mapa

Desligado por padrão. Com `FABRICA_AGENTES=ligada` e `FABRICA_MAPA=ligada`, ponha a etiqueta `agent:map` em um mapa aberto com `wayfinder:map`. Vale tanto para mapa novo quanto antigo. O mapa criado pela entrevista já nasce com `agent:map` quando `FABRICA_MAPA=ligada`; os antigos só entram por essa etiqueta. Retire `agent:map` para impedir novos passos. Isso não cancela uma etapa já pedida.

A cada dez minutos, o job `etapas` de `agent-promote-queued` usa a mesma trava `fabrica-reserva-etapa` da admissão e da retomada por cota. `FABRICA_MAPA_VAGAS` limita as reservas no repositório inteiro (padrão 2). Cada issue aberta com um pedido de [etapa](../fabrica-pesquisa.md) ou `agent:in-progress` ocupa uma vaga, mesmo fora de mapas. Sem vaga, a rodada espera. A admissão das etapas continua responsável por `FABRICA_TETO` e cota.

- Só filhas nativas do mesmo repositório, abertas, com uma única etapa e bloqueios concluídos. `wayfinder:task` nunca é despachada pelo mapa.
- Pesquisa recebe `agent:research`; protótipo, `agent:prototype`; medição, `agent:benchmark`. A própria etiqueta reserva a vaga. Atribuição, bloqueio, pedido anterior, ramo `etapa/N` ou entrega impedem redisparo, mesmo após edição. Se o evento se perder, o dono ou o Chief confere a execução e o ramo antes de repetir manualmente.
- Na pesquisa e na medição, o comentário no formato de `etapa.resposta` precisa vir da conta de `FACTORY_PAT`. O ciclo registra resumo e link em `## Decisions so far` e só então fecha a filha. A entrega também faz isso sem ciclo ativo. Se o link já existe na seção, não repete o registro. Se a versão mudou desde a leitura, a seção não é única ou a filha foi reaberta, cabe ao Chief conferir.
- A filha `wayfinder:grilling` sem rodada recebe `agent:grilling` e o [entrevistador](entrevista-da-fabrica.md) faz a primeira pergunta. Ela ocupa uma vaga até a pergunta sair; depois quem espera é o dono, que só responde. Se a execução falhar, a filha ganha `agent:blocked` e libera a vaga. Para tentar de novo, retire `agent:blocked` e `agent:grilling` e ponha `agent:grilling`.
- Protótipo entregue e pergunta feita geram um aviso ao dono na filha. Não há executor esperando resposta. O dono ou o Chief registra a escolha do protótipo e fecha a etapa.

Ensaio local, sem gravar no GitHub: `python -m unittest scripts.fabrica.test_passo_do_mapa`.
