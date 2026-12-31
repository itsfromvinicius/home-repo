# Diagnóstico de parada

Parte 1: só anota o destino que escolheria. Não repete, não etiqueta, não abre issue.

```
git checkout main && git pull
python -m scripts.fabrica.levantamento --desde 2026-12-28
```

Precisa do `gh` logado. O diagnóstico roda com o código da principal e não copia o log para a saída.

- Regras e travas: `scripts/fabrica/diagnostico.py`. Padrão novo entra com o teste dele.
- "desconhecida" no levantamento é o que falta ensinar, sempre a partir do log real.
- Antes de ligar ao laço: conferir o levantamento, depois a #1320. A chave que desliga o laço entra na ligação.
