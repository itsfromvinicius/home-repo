# Quando falta cota na Fábrica

**Não usar a assinatura do Codex no Actions deste repositório.** A [OpenAI](https://developers.openai.com/codex/auth/ci-cd-auth) diz: “Do not use this workflow for public or open-source repositories.” Isso inclui o exemplo com runner próprio. Para aproveitar uma cota já disponível, recomendo repasse assistido ao crew, como trabalho local supervisionado. Para troca automática, recomendo apenas a API, após autorização de gasto. Nada disso está ligado.

## Escolha de operação

- **Assinatura no Actions:** descartada. O arquivo de login equivale a uma senha. No cenário privado admitido, o cliente renova a sessão, mas é preciso preservar a última cópia, serializar usos e refazer login se revogada. Em runner descartável isso exige armazenamento seguro com escrita a cada atualização. Usa cota do plano, não crédito de API. Reversão hipotética: remover a integração e revogar a sessão exposta. [Guia de autenticação](https://developers.openai.com/codex/auth/ci-cd-auth).
- **Runner na VPS:** descartado mesmo com login persistente. O [GitHub](https://docs.github.com/en/actions/reference/security/secure-use#hardening-for-self-hosted-runners) alerta que uma PR externa pode comprometer a máquina. Esforço alto de isolamento e manutenção; há custo de máquina além do provedor. Persistência facilita renovação, não torna permitido o login da assinatura. Desfazer: desregistrar, descartar o ambiente e rotacionar credenciais em risco.
- **API no Actions:** esforço médio a alto. Projeto exclusivo, chave restrita só no serviço confiável, nunca em código de PR, logs ou artefatos. Usar código da base confiável, sem expor a chave ao shell do agente. Sem renovação interativa: rotacionar e revogar a chave. [Cobrança separada do ChatGPT](https://help.openai.com/en/articles/8156019); para voltar atrás, retirar a rota e revogar a chave. Ainda faltam integração, isolamento e controle de custo.
- **Crew na VPS:** sem runner, segredo transferido ou serviço que execute CI por assinatura. Trabalho local autorizado, com login próprio renovado pelo cliente e novo login pelo operador se necessário. Custa tempo do chief e cota disponível, não requer contratar API. Esforço inicial baixo para transferência manual, maior para preservar trabalho parcial. Desfazer: devolver a etapa à fila depois de conferir o último SHA e encerrar o trabalho local.

## O que o chief ainda precisa fazer

Ao confirmar falta de cota, o chief precisa **reservar a etapa sem concorrência com a retomada automática**, conferir origem e SHA, inspecionar o material salvo e designar um worker local autorizado. Não despachar PR externa, texto ou patch não confiável para execução na VPS. Não transformar esse repasse em ponte automática para o login do Codex. Sem reserva segura, manter a etapa parada.

O worker parte da mesma branch e PR, confere o que já entrou, completa apenas a pendência e devolve commit ou parecer na mesma PR. Se não há PR ainda, manter o vínculo com a issue e conferir se já existe entrega antes de abrir uma. Validar o head antes de publicar; se mudou, reconciliar primeiro. O chief confirma o recebimento antes de liberar a reserva. Continuam valendo [CI, prova e CLEAN independente na ponta](../fabrica.md).

Para não perder trabalho ainda faltam: salvar antes de o runner sumir um checkpoint durável (issue/PR, SHA inicial, etapa, autores, patch ou commits verificados, provas e próximo passo), reserva exclusiva compartilhada com a fila, confirmação de publicação por chave única e recuperação de reservas interrompidas. Sem isso não dá para prometer recuperar mudanças só no disco efêmero. Não transportar conversa, login ou sessão do agente.

## Quanto custaria usar API

**Medido no Claude, não no GPT**, em 30/12/2026. Amostra de conveniência de 12 artefatos `fabrica-*` com contagens completas. Médias arredondadas por execução, não uma PR acompanhada ponta a ponta. O [coletor](../../.sandcastle/agent-workflows/shared/measurement.ts) registra o último resultado; chamadas de extração separadas podem substituir a produção. Não é uma fatura completa.

| Etapa | n | Entrada | Escrita em cache | Leitura de cache | Saída |
|---|---:|---:|---:|---:|---:|
| Implementar | 5 | 47 | 115.764 | 1.979.578 | 30.872 |
| Revisar | 5 | 43 | 166.954 | 1.162.293 | 22.244 |
| Consertar | 2 | 33 | 69.488 | 952.624 | 23.955 |

Execuções no [Actions](https://github.com/itsfromvinicius/home-repo/actions), identificadas por `run_id` (consultar `actions/runs/{run_id}/artifacts` antes da expiração):

- [Implementar](https://github.com/itsfromvinicius/home-repo/actions/runs/52699519949): 52699519949, 52697072350, 52696855090, 52695650901, 52694540427.
- [Revisar](https://github.com/itsfromvinicius/home-repo/actions/runs/52701044498): 52701044498, 52697717944, 52695427753, 52698794099, 52694877927.
- [Consertar](https://github.com/itsfromvinicius/home-repo/actions/runs/52424605876): 52424605876, 52406649566.

**Estimativa em dólares.** [Preços oficiais Standard](https://developers.openai.com/api/docs/pricing) por milhão de tokens de entrada / entrada em cache / saída: GPT-5.4 mini 0,75 / 0,075 / 4,50; GPT-5.4 2,50 / 0,25 / 15,00. Até 272 mil tokens de entrada por chamada, não por etapa. Sugiro [mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini) para escrever e consertar pelo custo; reservar o modelo maior para revisão independente. A qualidade dessa combinação ainda não foi medida.

Para cada linha: `(entrada + escrita) × preço de entrada + leitura × preço de cache + saída × preço de saída`, dividido por um milhão. Na segunda coluna de custo, cobrar toda a leitura como entrada comum.

| Cenário | Cache igual ao Claude | Sem cache |
|---|---:|---:|
| Implementar | 0,37 | 1,71 |
| Revisar | 1,04 | 3,66 |
| Consertar | 0,23 | 0,87 |
| PR com uma de cada, antes de arredondar | **1,65** | **6,24** |
| 30 dias, 100% dessas PRs na API | **487** | **1.846** |
| 30 dias, 10% dessas PRs na API | 49 | 185 |

Ritmo observado: [69 PRs de branches agent/issue- em sete dias completos](https://github.com/itsfromvinicius/home-repo/pulls?q=is%3Apr+created%3A2026-12-23..2026-12-29+head%3Aagent%2Fissue-), abertas ou fechadas. Conferência: `gh pr list --state all --search 'created:2026-12-23..2026-12-29' --limit 500 --json headRefName --jq '[.[] | select(.headRefName | startswith("agent/issue-"))] | length'`. Projeção: 69 × 30 / 7 ≈ 296 PRs. Não sabemos quantas precisarão de troca. Se só uma etapa mudar, usar só aquela linha. Nova revisão após conserto soma outra revisão. Não inclui exploração, falhas, ferramentas pagas, infraestrutura ou rodadas extras. Tokenização, raciocínio e cache podem mudar; sem cache não é teto.

## Como cortar o gasto, se autorizado

1. No projeto dedicado, definir orçamento mensal, alertas e **Enforce a hard limit** em Limits. [Segundo a OpenAI](https://help.openai.com/en/articles/9186755-managing-your-work-in-the-api-platform-with-projects), sem essa opção o orçamento só monitora. Com ela, pedidos futuros falham ao atingir o gasto contabilizado; há atraso e pode haver pequeno excesso. Conferir se a opção está disponível antes de ativar. Alertas não bloqueiam.
2. Na Fábrica, propor para piloto US$ 10 por PR e US$ 50 por mês, com saldo inicial zero até autorização. Antes de **cada chamada**, reservar atomicamente nos dois saldos compartilhados o pior custo permitido (entrada sem desconto, saída limitada incluindo raciocínio, sem ferramentas tarifadas). Restringir modelos e contexto; bloquear se faltar saldo, preço ou leitura do registro. Debitar uso real e liberar a diferença após confirmação; manter reserva em timeout. Incluir tentativas paralelas e repetidas; sem crédito, preservar a etapa para retomada. Isso ainda não existe.

## Limite da implementação

`runStage` em `shared/common.ts` é uma entrada optativa, não chamada pelos workflows. Sem rota pede só Claude. Só o controlador confiável pode identificar autores, validar a origem do checkpoint e indicar cota; o texto do modelo não decide a troca. O adaptador verifica o formato, tenta no máximo uma alternativa e devolve o último checkpoint se faltar cota. Não salva estado entre jobs nem implementa GPT. Testar com `npm --prefix .sandcastle test -- stage-provider`.
