# Nível da mudança em regra da Fábrica

Etapa 1 do plano da [#1321](https://github.com/itsfromvinicius/home-repo/issues/1321), em modo sombra: anota o nível e o motivo no resumo da execução "Nível da regra (sombra)". Não libera, não bloqueia e não muda etiqueta.

O código é `scripts/fabrica/nivel.py`. O fluxo parte do `workflow_run` dos Freios, então o YAML e o classificador vêm da principal; a proposta é só lida pelo git. A nota fica na aba Actions, não na PR.

| Nível | Quando sai |
|---|---|
| conserto ou aperto | o diff só acrescenta casos em `scripts/**/test_*.py`; o que já estava no arquivo fica igual |
| afrouxamento | todo o resto, inclusive o que o diff não permite provar |

Sempre afrouxamento: a lista `SEMPRE` de `nivel.py` (o classificador e o teste dele, este documento, fluxos, ganchos, freios, mutação e o porteiro).

Limites conhecidos:

- PR com conflito ou de fork não roda os Freios ou não traz o commit: sem nota, ou afrouxamento por falha.
- Conserto de defeito em código sai como afrouxamento: o diff não distingue conserto de trava frouxa.
- O corpo de um teste novo não é analisado. Um teste novo que altere estado global sem desfazer passa como aperto.

Conferir à mão: `python -m scripts.fabrica.nivel <base> <head>`.
