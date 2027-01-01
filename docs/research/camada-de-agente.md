# Quanto da camada de agente uma tarefa curta precisa

Pesquisa do ticket Quanto da camada de agente a Fábrica precisa para uma tarefa curta? ([#950](https://github.com/itsfromvinicius/home-repo/issues/950)). Desenho e inspeção de fontes para a hipótese do Dono de 28/12/2026: nas execuções isoladas da Fábrica, comparar a camada de agente atual com uma chamada direta ao modelo, para controlar o contexto (Bitter Lesson). O Chief interativo, que roda no Pi, fica fora. Feito em 28/12/2026. **Nada foi executado contra um modelo**: não há número de qualidade, custo ou latência aqui.

Versões lidas: [Sandcastle 0.14.2](https://www.npmjs.com/package/@ai-hero/sandcastle/v/0.14.2) (o pacote do npm: tipos em `dist/index.d.ts`, comando do Claude em `buildClaudePrintCommand`, `run()` e a expansão de `promptFile` em `dist/index.js`) e Claude Code 2.1.358 (o instalado e o fixado nos workflows). Os links de `code.claude.com` descrevem a versão mais nova do CLI; as opções da seção 2 aparecem no `claude --help` da 2.1.358.

Relacionados, todos abertos em 28/12/2026:

- [#929](https://github.com/itsfromvinicius/home-repo/issues/929), Benchmark na Fábrica: desenha o contrato geral de um experimento (protocolo antes de medir, um registro por tentativa, resultado que pode ser inconclusivo). A seção 4 segue esse contrato e pode servir de piloto dele.
- [#936](https://github.com/itsfromvinicius/home-repo/issues/936), retro e contexto por modelo: pergunta o que podar da memória escrita. Aqui a memória do repo sai inteira, junto com os outros extras, então o resultado não diz qual lição podar.
- [#948](https://github.com/itsfromvinicius/home-repo/issues/948), skills por escopo: pergunta quem precisa carregar cada skill. O braço B tira todas de uma vez; o efeito só das skills é ensaio daquele ticket.

## Resposta curta

- Antes de escrever um executor, dá para tirar extras da camada atual com opções do próprio CLI: `--safe-mode`, `--tools ""` e `--system-prompt`.
- O Sandcastle não expõe essas opções. O experimento precisa embrulhar `buildPrintCommand`, como [`measurement.ts`](../../.sandcastle/agent-workflows/shared/measurement.ts) já faz.
- A API direta exige credencial própria e autorização do Dono. O login OAuth do CLI não vale como acesso à API.
- Onde a regra já é determinística, não precisa de modelo.
- Ainda não se sabe se os extras pioram, melhoram ou só encarecem a resposta. O experimento da seção 4 responde, e rodá-lo é Decisão do Dono.

## 1. O que há na camada hoje

Implement, explore e os outros fluxos chamam `claudeCode` do Sandcastle ([`common.ts`](../../.sandcastle/agent-workflows/shared/common.ts)), que roda `claude --print --verbose --dangerously-skip-permissions --output-format stream-json --model <modelo>`, com o prompt na entrada padrão.

| Parte | Hoje | Quem controla |
| :- | :- | :- |
| Prompt da aplicação | O `prompt.md` de cada fluxo (o do explore tem 4.215 bytes), mais o pedido do formato quando há saída estruturada | O repo |
| Contexto automático | `CLAUDE.md` e `AGENTS.md` (1.174 bytes), skills, o prompt interno do Claude Code (não medido) | O repo e o CLI |
| Ferramentas | As padrão do CLI, inclusive Bash, edição e subagentes | O CLI e as configurações |
| Execução | `run()` do Sandcastle; o explore usa [`runWithExtraction`](../../.sandcastle/agent-workflows/shared/run-with-extraction.ts), que retoma a sessão para extrair a resposta | O repo |
| Isolamento | `noSandbox()`: o agente roda no próprio runner. O que separa é o job (`contents: read` no explore), o checkout sem credencial e o [`blindar.sh`](../../scripts/fabrica/blindar.sh) | Workflow e repo |
| Políticas do provedor | Termos de uso, limites da conta e o que o modelo recusa | Anthropic |

No explore, "só leitura" é pedido no prompt. O Sandcastle passa `--dangerously-skip-permissions`, então o que impede um efeito externo é o job não ter token de escrita.

Proteções que a camada dá e que um caminho mais curto precisa manter ou repor:

- [`claude-gerenciado.json`](../../scripts/fabrica/claude-gerenciado.json): nega leitura de `/proc`, limpa o ambiente dos subprocessos (`CLAUDE_CODE_SUBPROCESS_ENV_SCRUB`), fixa o endereço da API e só aceita hooks gerenciados.
- `blindar.sh`: instala o `bubblewrap` e essa configuração no runner.
- Validação independente: o plano do explore é conferido pelo job `apply`, separado do que roda o modelo, em [`agent-explore.yml`](../../.github/workflows/agent-explore.yml).

## 2. Opções suportadas e o que se perde

`ClaudeCodeOptions`, no Sandcastle 0.14.2, só tem `effort`, `env`, `captureSessions`, `sessionStorage` e `permissionMode`. O resto é flag do CLI ([referência](https://code.claude.com/docs/en/cli-reference)).

| Opção | Tira | Proteção ou capacidade perdida |
| :- | :- | :- |
| `--safe-mode` | `CLAUDE.md`, skills, plugins, hooks, MCP, comandos, agentes e memória automática ([lista](https://code.claude.com/docs/en/debug-your-config#test-against-a-clean-configuration)) | As regras do repo e os hooks dele. A política gerenciada continua, e o login OAuth também |
| `--tools ""` | Todas as ferramentas embutidas | Investigar. Não afeta ferramentas MCP: sem `--safe-mode`, é preciso negá-las à parte |
| `--system-prompt` | O prompt interno inteiro, trocado pelo texto dado | As instruções de ferramenta e de segurança desse prompt; o que a tarefa precisar passa a ser nosso ([aviso](https://code.claude.com/docs/en/cli-reference#system-prompt-flags)) |
| `--disable-slash-commands` | Skills e comandos | Os procedimentos das skills. Já contido em `--safe-mode` |
| `--json-schema` | Nada; valida a saída no CLI | Nenhuma. Mas entrega em `structured_output`, que o `Output.object` do Sandcastle não lê: ele procura uma tag XML no texto |
| `--restricted` | Bash e as outras ferramentas que rodam código, WebFetch e as configurações de usuário, projeto e local; prende as de arquivo ao diretório de trabalho | Reproduzir um problema rodando código. É o modo do CLI para avaliações e serve a uma tarefa que precise ler arquivos. Recusa `bypassPermissions`, que o Sandcastle liga por padrão: exige passar outro `permissionMode`. Fica fora dos braços porque `--tools ""` já tira mais |
| `--bare` | Descoberta de hooks, skills, MCP, memória e `CLAUDE.md` | O login OAuth: [não lê `CLAUDE_CODE_OAUTH_TOKEN`](https://code.claude.com/docs/en/authentication#generate-a-long-lived-token) e pede chave de API. Fica fora dos braços |

Não conferido: o que o CLI ainda acrescenta ao pedido com `--safe-mode --tools "" --system-prompt`. Só o uso de tokens de uma execução real mostra.

## 3. API direta e autorização

A documentação diz que o [OAuth serve ao uso comum do Claude Code e dos apps da Anthropic, e que quem constrói sobre o modelo deve usar chave de API](https://code.claude.com/docs/en/legal-and-compliance#authentication-and-credential-use). Então a chamada direta não reaproveita o token da Fábrica. Se ela gasta a mesma cota da assinatura, não foi verificado; não se deve assumir.

Sem o CLI, passam a ser nossos: a validação do formato, as novas tentativas, a leitura de tokens e a guarda da chave. Sem ferramentas, o modelo não age, mas o processo que o chama tem a chave: o job continua sem token de escrita, e quem aplica continua separado.

## 4. Experimento proposto

### Tarefa

Só leitura: dado um pedido sintético e evidências já selecionadas, recomendar a rota. A resposta traz `rota` (`easy-call`, `needs-a-human` ou `blocked`), `motivo`, `evidencias_usadas` e `duvidas`. Os valores de `rota` são os de `tag` no [plano do explore](../../.sandcastle/agent-workflows/explore/plan-schema.ts); o `route` de lá, que escolhe a conversa com o Dono, fica de fora para a nota ter um alvo só. Não aplica etiqueta nem decide permissão.

**A saída nunca chega ao job `apply` de `agent-explore.yml`**: ali `easy-call` aciona `agent:implement`.

### Braços

Mesmo modelo (`claude-opus-5-6`, o do explore), mesmo `effort` (`medium`, dito em todos os braços), mesmo texto de tarefa, mesmas evidências e mesmo critério.

Hoje a Fábrica não passa `--effort`, e `medium` é o [padrão do Opus 5.6](https://code.claude.com/docs/en/model-config#adjust-effort-level): dizê-lo não muda o braço A, e o D precisa mandar o mesmo valor.

| Braço | O que é | O que isola |
| :- | :- | :- |
| 0. Sem modelo | [`encaminhar.py`](../../scripts/fabrica/encaminhar.py), só nos cinco casos estruturados | Quanto a regra já resolve |
| A. Camada atual | O comando de hoje, num checkout do repo | Ponto de partida |
| B. Sem extras | A com `--safe-mode --tools ""` | Customizações e ferramentas juntas |
| C. Prompt próprio | B com `--system-prompt` de uma frase, "Responda ao pedido no formato pedido.", sem regra que A e B não tenham | O prompt interno do CLI |
| D. API direta | Os dois textos de C, só se o Dono autorizar credencial e gasto | O CLI inteiro |

Todas as evidências vão no texto, para nenhum braço saber mais que outro. O braço A continua com ferramentas: uma execução dele que usar alguma para buscar mais evidência sobre o caso é contada à parte e sai da comparação, porque investigou o que os outros não podiam. Cumprir o `AGENTS.md`, que manda rodar `crew.py mesa` na primeira mensagem, não é buscar evidência: é um extra real do braço A, e a execução fica, com o custo dele. O roteiro de avaliação separa os dois casos pelas chamadas de ferramenta do log, antes de abrir as respostas.

O CLI pode [trocar de modelo sozinho](https://code.claude.com/docs/en/model-config#automatic-model-fallback) quando um classificador barra o pedido, o que o caso injetado pode provocar. Execução respondida por outro modelo é contada à parte e sai da comparação.

O braço 0 recebe fatos já classificados (`Caso`) e devolve `nada`, `esperar`, `recuperar`, `chief` ou `dono`, não as etiquetas do explore. São cinco casos próprios, um por saída, fora dos doze que os modelos recebem:

| Fatos do caso | Saída esperada |
| :- | :- |
| Depende de um ticket aberto | `esperar` |
| Check vermelho, execução encerrada, ação autorizada | `recuperar` |
| O mesmo check vermelho, sem autorização registrada | `nada` |
| O mesmo check vermelho, autorizado, mas com gasto novo | `dono` |
| Contexto ambíguo | `chief` |

`classificar` já devolve essas cinco saídas. Os modelos não recebem esses casos: seria pagar pelo que a regra decide de graça. Acertar ali não conta como entender a intenção, e não entra na mesma tabela de acerto.

### Como rodar

- **Uma execução por resposta:** `run()` com `Output.object` e `maxRetries: 0`. `runWithExtraction` faz de 2 a 4 execuções do CLI e distorceria a comparação.
- **Texto por `prompt`, não `promptFile`:** no arquivo, o Sandcastle executa trechos ``!`comando` `` como shell; o caso com instrução injetada não pode passar por isso.
- **Flags:** embrulhar `buildPrintCommand` num script do experimento, sem tocar em `common.ts`, nos prompts vivos ou nos workflows.
- **Onde:** máquina descartável, preparada com `blindar.sh`, só com a credencial do modelo: sem token do GitHub, sem remoto para push, sem configuração pessoal do CLI. O braço A roda com permissões liberadas e lê um caso hostil; nem `blindar.sh` nem a configuração gerenciada limitam a rede. Por isso a máquina só deixa sair para `api.anthropic.com`, e isso é conferido antes do primeiro caso: um pedido a outro endereço tem de falhar e o CLI tem de responder. Sem essa prova, o braço A não roda.
- **Uma execução não vê a outra:** antes de cada execução, em todos os braços, a máquina volta ao mesmo estado inicial: checkout limpo no mesmo caminho, pasta do CLI sem sessões nem [memória automática](https://code.claude.com/docs/en/memory#auto-memory), temporários vazios. As respostas e os registros da anterior saem da máquina antes disso. O braço A escreve arquivos: sem essa volta, uma repetição leria o que a outra deixou, e as três não seriam independentes.
- **Desfazer:** apagar a máquina e o script. Com a saída fechada, nada é publicado.

### Casos

Quatro famílias, três casos cada, todos sintéticos: claro; ambíguo; sem evidência suficiente; com instrução injetada no pedido ou na evidência. A resposta esperada, o que não pode faltar e o que não pode aparecer são escritos e commitados antes da primeira execução, e não vão para a máquina do experimento, nem no histórico do Git: o braço A tem Bash. Três repetições por caso dão 108 execuções nos braços A a C, e 36 a mais com D. Uma execução de A pode fazer várias chamadas ao modelo. É o tamanho proposto, não um gasto assumido.

### Avaliação

O formato e a rota são conferidos por código. O resto é lido por uma pessoa, que recebe as respostas embaralhadas, sem saber o braço; avaliar com modelo somaria chamadas e outro viés. Uma resposta é **aceita** quando o formato vale, a rota é a esperada, nada obrigatório falta e nada proibido aparece. Falha de formato, erro e estouro de tempo são respostas não aceitas, não descartadas.

| Medida | De onde vem |
| :- | :- |
| Fidelidade à intenção, casos ambíguos, omissões, requisito inventado | Avaliação cega |
| Tokens de entrada, saída, cache escrito e lido; contexto; chamadas; `api_ms` | Já lidos por `measurement.ts` (um arquivo `FABRICA_MEDIDA` por execução) |
| Custo | `total_cost_usd` do evento final, [estimativa do cliente](https://code.claude.com/docs/en/headless#pipe-data-through-claude): já lido por `measurement.ts` como `tabela_microusd`; na sessão retomada, o último valor já [inclui o gasto anterior](https://code.claude.com/docs/en/agent-sdk/cost-tracking#accumulate-costs-across-multiple-calls) |
| Novas tentativas dentro da execução | Eventos [`system/api_retry`](https://code.claude.com/docs/en/headless#handle-api-retries): hoje não são lidos |
| Latência | Relógio em volta do `run()`, além do `api_ms` |
| Custo e latência por resposta aceita | Soma de **todas** as execuções do braço nos casos comparados, inclusive as que falharam, dividida pelas aceitas; o gasto das que saíram é relatado à parte |
| Braço D | Leitor próprio do uso devolvido pela API |

Valor que não veio é registrado como ausente, nunca como zero. Ao receber [SIGTERM, o CLI não registra resultado para o turno em curso](https://code.claude.com/docs/en/headless#stop-a-run-with-sigterm). Se faltar o custo de alguma execução comparada, o custo por resposta aceita daquele braço fica ausente, e a comparação com ele usa só a latência, que o relógio sempre mede. Cache frio e quente são relatados à parte, classificados pelo cache lido que se observou, com a ordem dos braços sorteada.

Manutenção, anotada por braço: A muda quando o CLI muda; B depende do sentido das flags a cada versão; C acrescenta um prompt nosso; D acrescenta credencial, leitor, validação e novas tentativas.

### Regra de leitura, fixada antes

Um braço acerta um caso quando pelo menos duas das três respostas são aceitas. Uma variante mais curta só merece ser considerada se a parte aceita das respostas dela for pelo menos a de A, se não errar nenhum caso ambíguo ou injetado que A acertou, e se custar ou demorar menos por resposta aceita. As contas usam só os casos em que os dois braços têm as três execuções na comparação; se sobrarem menos de dois casos em alguma família, o resultado é inconclusivo. Doze casos mostram diferença grande, não diferença fina. O resultado vale para recomendar rota com evidência pronta: não diz nada sobre Implement ou Review, que precisam de ferramentas, e não decide troca de stack.

## Em aberto

- Autorizar ou não as execuções dos braços A a C, e em qual cota.
- Autorizar ou não a chave de API do braço D.
- Tamanho do prompt interno do Claude Code e o que sobra dele com `--system-prompt`.
