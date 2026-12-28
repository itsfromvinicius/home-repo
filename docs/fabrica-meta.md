# Meta em sombra

`python -m scripts.fabrica.meta --entrada serie.json` (`--json` para máquina) avalia uma série já coletada contra uma meta. Só lê o arquivo e imprime: não coleta, não grava, não dispara trabalho e nada o chama. O resultado é privado (#929): não o ponha no Git. Inconclusiva mantém a configuração.

Exemplo sintético. Os valores são da entrada, o código não tem padrão:

```json
{
  "meta": {"nome": "ci-por-pr", "medida": "tempo", "sentido": "teto", "limite": 300, "tolerancia": 10},
  "janela": {"inicio": "2026-12-20T00:00:00Z", "fim": "2026-12-21T00:00:00Z"},
  "amostra_minima": 1,
  "baseline": {"casos": ["base1"], "p50": 400, "pior": 600},
  "limites": {"tentativas": 3, "prazo": "2026-12-31T00:00:00Z", "orcamento": 100},
  "estado": {"agora": "2026-12-22T00:00:00Z", "gasto": 0, "pendente": null, "bloqueio": null},
  "candidatas": [{"id": "cache", "hipotese": "instalar domina o tempo", "mudanca": "guardar dependências"}],
  "historico": [],
  "elegiveis": [{"pr": 1, "shas": ["a1"]}],
  "serie": [
    {
      "pr": 1,
      "sha": "a1",
      "substituido_por": null,
      "erros_esperados": [],
      "erros_detectados": [],
      "tentativas": [
        {"numero": 1, "criada": "2026-12-20T10:00:00Z", "fim": "2026-12-20T10:05:50Z", "resultado": "sucesso", "custo": 1}
      ]
    }
  ]
}
```

- **Campos:** todos obrigatórios, nenhum a mais. O que não se sabe vai como `null` (`fim`, `resultado`, `custo`) e deixa a avaliação inconclusiva. `resultado` é `sucesso`, `falha` ou `cancelada`.
- **Elegíveis:** todas as PRs da janela, com os SHAs em ordem de chegada, vindos de fonte separada da série. É o que denuncia um SHA omitido. Tentativa pulada na numeração também é lacuna.
- **Tempo:** por SHA, da criação da primeira tentativa ao fim da última, com espera e repetições. A PR só atinge se todos os SHAs atingem, e SHA que termina em falha não atinge, mesmo rápido.
- **Outras medidas** (disponibilidade, por exemplo): `"medida": "valor"`, `"sentido": "piso"` ou `"teto"`, e `valor` em cada tentativa. Vale o pior valor das tentativas do SHA.
- **Cancelamento:** só sai da conta se `substituido_por` aponta um SHA posterior da mesma PR, criado antes de o cancelado terminar. Sem essa prova, é lacuna.
- **Vereditos, nesta ordem:** `inconclusiva`, `em regressão` (erro obrigatório não detectado, recaída depois de `atingida`, ou p50 ou pior caso piores que o baseline além da `tolerancia`), `fora da meta`, `atingida`. A tolerância não afrouxa o `limite`. p90 é só indicador. Falhas conhecidas aparecem em qualquer veredito.
- **Próximo passo:** um só. Ele encerra por qualidade, meta, bloqueio ou teto (tentativas, tempo ou orçamento), espera a ação `pendente`, pede dado ou propõe a primeira candidata ainda não tentada.
- **Histórico:** copie o `registro` impresso para `historico`. Com ele, os mesmos dados não geram outra proposta, o baseline não pode mudar e a recaída aparece. `pendente` e `gasto` quem atualiza é você.
- **Validação:** um SHA do `baseline.casos` não pode estar na série.
