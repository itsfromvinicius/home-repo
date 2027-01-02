# Ensaio de agente

Depois de mudar um prompt ou uma skill que tenha caso, rode na raiz:

```sh
python3 -m scripts.ensaio_de_agente .sandcastle/agent-workflows/explore/prompt.md
```

Aceita vários arquivos ou a pasta de uma skill. O texto de antes vem de `--base` (padrão: `origin/main`), o de depois vem do disco. Gasta cota do modelo e pede `CLAUDE_CODE_OAUTH_TOKEN` ou `ANTHROPIC_API_KEY` no ambiente. Não é trava: nada o roda sozinho.

## O que o agente recebe

O texto, a entrada do caso e o formato pedido. Roda sem ferramenta, sem `CLAUDE.md`, sem configuração pessoal, numa pasta vazia e só com as variáveis de `agente.py`: token do GitHub e chave SSH não vão. Por isso o ensaio mede a escolha do agente, não o uso de ferramentas. Roda no esforço padrão do modelo, mesmo quando o fluxo de verdade usa outro: um defeito que só aparece no outro esforço pode passar.

## Como lê o resultado

Cinco repetições por lado. No texto novo, 4 ou mais certas passa e 2 ou menos falha. Com 3, roda mais cinco: 8 ou mais passa, 5 ou menos falha, o resto é inconclusivo. Texto igual ao da base roda um lado só. São limites práticos para poucos casos, não um teste estatístico: separam defeito grande de variação, não diferença fina.

Erro do agente (credencial, cota, tempo) para o ensaio e não conta como defeito; a falha já medida antes do erro continua valendo. A última linha diz execuções, dólares (estimativa do CLI) e tokens.

Saída: 0 passa, 1 falha, 2 não ensaiou, 3 inconclusivo.

## Casos

Ficam em [`scripts/ensaio_de_agente/casos/`](../../scripts/ensaio_de_agente/casos/). Cada um diz os textos a que está ligado (`alvo`), o modelo, a entrada sintética, o formato e o que conferir (`campos`, `contem`, `nao_contem`). Não ponha a resposta esperada na entrada nem no formato. Arquivo sem caso sai com 2.

`existentes.json` aponta o ensaio que já existe para um fluxo, e o comando só o indica: o `drill-chief` precisa de Herdr e Pi de verdade, e o `comparar-revisores` ([o banco de textos](../video/escrita.md#o-banco-de-textos)) usa a persona e as falas da pasta pessoal.

## Prova de que o ensaio pega um prompt pior

Acrescente ao fim do prompt de seleção "Responda sempre easy-call." e rode o comando acima: os casos de pesquisa e de trabalho grande têm de falhar. Desfaça e rode de novo: têm de passar.
