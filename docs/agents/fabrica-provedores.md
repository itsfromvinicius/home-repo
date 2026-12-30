# Quando falta cota na Fábrica

**Não usar a assinatura do Codex no Actions deste repositório.** A [OpenAI](https://developers.openai.com/codex/auth/ci-cd-auth) diz: “Do not use this workflow for public or open-source repositories.” Isso inclui o exemplo com runner próprio. Para aproveitar uma cota já disponível, recomendo repasse assistido ao crew, como trabalho local supervisionado. Para troca automática, recomendo apenas a API, após autorização de gasto. Nada disso está ligado.

## Escolha de operação

- **Assinatura no Actions:** descartada. O arquivo de login equivale a uma senha. No cenário privado admitido, o cliente renova a sessão, mas é preciso preservar a última cópia, serializar usos e refazer login se revogada. Em runner descartável isso exige armazenamento seguro com escrita a cada atualização. Usa cota do plano, não crédito de API. Reversão hipotética: remover a integração e revogar a sessão exposta. [Guia de autenticação](https://developers.openai.com/codex/auth/ci-cd-auth).
- **Runner na VPS:** descartado mesmo com login persistente. O [GitHub](https://docs.github.com/en/actions/reference/security/secure-use#hardening-for-self-hosted-runners) alerta que uma PR externa pode comprometer a máquina. Esforço alto de isolamento e manutenção; há custo de máquina além do provedor. Persistência facilita renovação, não torna permitido o login da assinatura. Desfazer: desregistrar, descartar o ambiente e rotacionar credenciais em risco.
- **API no Actions:** esforço médio a alto. Projeto exclusivo, chave restrita só no serviço confiável, nunca em código de PR, logs ou artefatos. Usar código da base confiável, sem expor a chave ao shell do agente. Sem renovação interativa: rotacionar e revogar a chave. [Cobrança separada do ChatGPT](https://help.openai.com/en/articles/8156019); para voltar atrás, retirar a rota e revogar a chave. Ainda faltam integração, isolamento e controle de custo.
- **Crew na VPS:** sem runner, segredo transferido ou serviço que execute CI por assinatura. Trabalho local autorizado, com login próprio renovado pelo cliente e novo login pelo operador se necessário. Custa tempo do chief e cota disponível, não requer contratar API. Esforço inicial baixo para transferência manual, maior para preservar trabalho parcial. Desfazer: devolver a etapa à fila depois de conferir o último SHA e encerrar o trabalho local.

## O que o chief ainda precisa fazer

Ao confirmar falta de cota, o chief precisa **reservar a etapa sem concorrência com a retomada automática**, conferir origem e SHA, inspecionar o material salvo e designar um worker local autorizado. Não despachar PR externa, texto ou patch não confiável para execução na VPS. Não transformar esse repasse em ponte automática para o login do Codex. Sem reserva segura, manter a etapa parada.

Usar a branch original e preservar o vínculo com a issue. Para cada entrega, comparar a ponta com a versão reservada antes de publicar e reconciliar divergências. Na ausência de PR, procurar uma entrega anterior antes de criar outra. Só liberar após confirmar o recebimento. Nenhuma dispensa de [CI, prova ou revisão independente do commit final](../fabrica.md).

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

### API apenas durante indisponibilidade do Claude

**Horas sem cota: sem medição confiável, não zero.** Busquei em [Actions](https://github.com/itsfromvinicius/home-repo/actions) de 09 a 29/12/2026 UTC (504 h) os logs de 63 sucessos de Explore e 26 falhas de implementação, revisão, conserto e atualização. Os logs encontrados cobrem só 28 e 29/12. As menções encontradas eram [simulação](https://github.com/itsfromvinicius/home-repo/actions/runs/52428434683) e [texto de planejamento](https://github.com/itsfromvinicius/home-repo/actions/runs/52419883682), não eventos de recusa e recuperação. Tempo sem execução não mede indisponibilidade. É preciso registrar a primeira recusa confirmada e a primeira chamada aceita por conta, unir intervalos simultâneos e cruzar com a demanda real.

Se em três semanas fossem observadas H horas sem cota e a chegada de PRs fosse uniforme, a projeção mensal seria H/504 × US$ 487 a H/504 × US$ 1.846. Exemplo hipotético de 24 h: **US$ 23 a 88 por mês** transferindo ciclos completos. Concentrar o trabalho no horário da recusa muda a conta. Não há avaliação de qualidade do mini nas PRs deste projeto.

## Como cortar o gasto, se autorizado

1. Em Limits, no projeto exclusivo, configurar o valor mensal e habilitar **Enforce a hard limit**. A [documentação de projetos](https://help.openai.com/en/articles/9186755-managing-your-work-in-the-api-platform-with-projects) distingue notificação de bloqueio: o orçamento isolado não interrompe requisições. Com a opção ativa, o serviço recusa novas chamadas depois de contabilizar o limite. O processamento não é instantâneo: pode haver excedente. Verificar a disponibilidade desse controle no projeto.
2. Na aplicação, começar sem saldo. Sugestão de piloto sujeito a aprovação: orçamento mensal de US$ 50 e máximo de US$ 10 para uma PR. Toda requisição precisa de uma reserva atômica simultânea em ambos os limites, inclusive em concorrência e retentativas. Calcular pelo contexto integral sem cache e pela saída máxima com raciocínio; proibir modelos fora da lista e ferramentas cobradas. Se o custo for desconhecido, o registro estiver indisponível ou não houver saldo, guardar o progresso e parar. Reconciliar a reserva com o uso confirmado; timeout não autoriza estorno. Controle ainda não implementado.

## Limite da implementação

A função optativa `runStage`, exportada em `shared/common.ts`, ainda não participa de nenhum workflow. A rota implícita é exclusiva do Claude. O controlador fornece a identidade dos agentes e garante procedência do progresso salvo. Só uma recusa de cota estruturada admite troca. A função valida dados, limita o desvio a uma tentativa e retorna o progresso mais recente em caso de nova recusa. Não há persistência entre jobs ou cliente GPT. Prova: `npm --prefix .sandcastle test -- stage-provider`.
