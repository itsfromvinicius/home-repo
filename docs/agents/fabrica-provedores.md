# Repasse de etapas da Fábrica

A Fábrica continua com Claude. A escolha para um possível repasse é uma assinatura do Codex em uma VPS privada, com uma conta fixa e sem API paga. Ao atingir o limite, guardar a pendência, avisar e esperar. Não há executor ativo, runner registrado ou login de assinatura no Actions.

A [OpenAI](https://developers.openai.com/codex/auth/ci-cd-auth) exclui repositórios públicos do procedimento de autenticação por conta em CI. O [CLI local](https://developers.openai.com/codex/noninteractive) reutiliza o login salvo, mas isso não esclarece se a VPS pode buscar automaticamente tarefas deste repositório público. A execução fica desligada até esclarecer esse uso com o dono.

## Condições do repasse

- Só reconhecer cota pelo código de parada `quota` do controlador, registrado em recibo autenticado. Uma frase ou objeto produzido pelo modelo não comprova o motivo da parada.
- O progresso salvo vale para um único SHA. Usar a chave `(repo, issue, etapa, recibo)` para impedir duplicação. Validar a ponta e consumir o registro atomicamente. Uma tentativa ambígua requer conferência, nunca repetição automática.
- Para revisar, exigir um histórico completo e verificável de quem escreveu, inclusive antes da retomada. Qualquer participante da escrita fica impedido de revisar. Sem identidade ou com histórico vazio ou incompleto, interromper a revisão.
- A entrega retorna à etapa que parou. O repasse não dispensa os testes da PR nem a avaliação por um revisor independente.

O ensaio cobre somente busca, reserva e diário com GitHub simulado. Não executa pedidos, não publica resultados e não aprova revisões. Conferir com `python -m unittest scripts.fabrica.test_repasse`.
