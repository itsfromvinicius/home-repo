# Pesquisa GPT na VPS (desligada)

Piloto local para [#1126](https://github.com/itsfromvinicius/home-repo/issues/1126). Não muda `agent:research`, não substitui Claude quando acaba a cota e não usa Actions. A [restrição da OpenAI](https://developers.openai.com/codex/auth/ci-cd-auth) para repositórios públicos continua valendo. Antes de ativar, confirmar a permissão para a automação local por assinatura. Usar só a sessão da crew já autenticada por conta, sem chave de API, com `gh` do github.com e Herdr na VPS. O script não configura nem verifica a origem das credenciais do Pi.

1. Na raiz confiável do clone principal na VPS, ligar em primeiro plano: `python -m scripts.fabrica.gpt --ligar`. Sem essa opção não há consulta. Uma varredura por minuto, sem serviço nem timer. Erros interrompem o processo.
2. Em uma issue aberta, escrita pelo dono e sem edições, com `wayfinder:research`, o dono aplica `gpt:research` (etiqueta proposta, ainda não criada). Não aplicar `agent:research` junto. Eventos antigos com a etiqueta ainda presente também contam. O último evento da etiqueta tem de ser uma inclusão pelo ID do proprietário. Remover e recolocar é **novo pedido**. Não há comentário de recusa em issue de terceiro: o motivo sai no terminal. Nenhum comentário entra na pesquisa, nem do dono. Título e corpo vão em JSON separado, nunca na linha de comando. Isso não isola as ferramentas da crew em sandbox.
3. A primeira leitura do worker iniciado anuncia hora, modelo e SHA. O resultado traz resumo, aprendizado e conteúdo de `ETAPA.md` na própria issue, sem criar ramo remoto, issue filha ou PR. Antes de enviar confere evento, material de entrada, SHA inicial, modelo, formato e privacidade.
4. Desligar: **Ctrl+C**. Cessa a busca e a publicação; não cancela Tarefa já entregue à crew, inclusive em fila. Ao religar, volta a acompanhar a mesma Tarefa.

## Se parar

Uma VPS, um usuário, um diário `~/.fabrica-gpt/diario.db`. Não apagar. Da [#1245](https://github.com/itsfromvinicius/home-repo/pull/1245) servem a reserva anterior ao efeito externo e a reconciliação sem expiração. Não há recibo de cota, disputa de etiquetas com o promotor ou troca de provedor.

Conferir `SELECT evento, fase FROM pedidos WHERE fase!='feito'`, a pasta local do número do evento, a fila e o worker `home-gpt-<evento>`. `reservado` pode significar queda antes ou depois do spawn; `ativo` espera relatório e saída; `publicando` pode já ter enviado o resultado. O diário impede outro disparo, não garante entrega após queda. Se a tentativa ficou ambígua, com o executor parado, verificar a issue e a crew antes de marcar **somente aquele evento** como `feito` no diário. Nunca liberar com worker ainda vivo ou enfileirado. Para refazer, o dono reaplica a etiqueta.

## A/B — desenho, não é um comando instalado

`python -m scripts.fabrica.ab --evento ID` usaria um único `pedido.json` congelado pelo executor e dois worktrees limpos no `sha` desse arquivo. Ambos recebem a mesma instrução de pesquisa e os mesmos bytes de entrada. Recusar qualquer diferença no HEAD ou na entrada, não usar a issue ao vivo. Guardar a saída de cada um em pasta privada separada; nada de publicar as duas. Medir segundos entre início e término e tokens totais informados pela sessão, sem estimar por caracteres. Para [#1145](https://github.com/itsfromvinicius/home-repo/issues/1145), o comando renderizaria os dois registros locais assim (saída = caminho):

```python
def tabela(claude, gpt):
    if not claude.get("sha") or not claude.get("pedido"):
        raise ValueError("par incompleto")
    if any(claude[k] != gpt.get(k) for k in ("sha", "pedido")):
        raise ValueError("par diferente")
    print("Modelo | Saída | Segundos | Tokens")
    print("---|---|---|---")
    for modelo, dados in (("Claude", claude), ("GPT", gpt)):
        valores = [dados.get(k) for k in ("saida", "segundos", "tokens")]
        print(modelo, *("ausente" if v is None else v for v in valores), sep=" | ")
```

Prova local do executor, sem GitHub nem modelos reais: `python -m unittest scripts.fabrica.test_gpt`.
