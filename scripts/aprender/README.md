# Voz diária

Roda uma vez por dia, depois da coleta. Lê as revisões do dono (posts, roteiro, barra), as falas, os posts e a fala improvisada nos vídeos. Uma única chamada extrai regras e sugere ideias de post; o resultado é gravado na pasta privada `~/video-dados/persona`:

| Arquivo | O que tem |
| --- | --- |
| `voz/regras.md` | perfil de voz em quatro partes (vocabulário, estrutura, jeito de falar, como defende uma opinião), com exemplo, data e contagem |
| `voz/como-pensa.md` | decisões, princípios e aprendizados |
| `voz/atualizada.json` | última atualização boa da voz: horário, fontes usadas e total de regras alteradas |
| `voz/proposta-perfil.diff` | proposta semanal para o perfil |
| `autoconhecimento/observado.md` | anotações pessoais dele, com padrões |
| `ideias/banco.md`, `ideias/ranking.md` | banco de ideias (frase, palavras dele, data, fonte, formato; repetida conta como força) e os resultados dos posts do X por formato e idade da leitura, com a cobertura |
| `ideias/da-voz.jsonl` | as ideias desta leitura, separadas do `ideias.jsonl` do coletor |

`python3 -m scripts.aprender.atualizada` diz se a voz está atualizada hoje (código de saída 0) ou não (1). Outro comando usa `certo, frase = atualizada.conferir()`. Uma rodada com trechos pendentes, falha ou `--sem` não conta como atualização.

`perfil.md` só muda com `python3 -m scripts.aprender aprovar`; `recusar` descarta a proposta.

Teto de 250 mil tokens por dia: ao chegar nele a rodada para, avisa o chief ; sobras entram na próxima rodada.

O serviço passa `--com-whatsapp` (o dono decidiu em 25/12): só as mensagens dele, depois dos filtros. Mensagem sensível sai com as próximas (janela de 10 minutos por conversa); nomes de `terceiros.txt` viram `[pessoa]`; na dúvida, fica fora. `--com-intimo` o serviço não passa: precisa de um sim próprio do dono.

As listas do filtro não ficam no repositório: vão em `sensiveis.json` na pasta privada, com as chaves `temas`, `sempre`, `conversa` (só WhatsApp e chief), `terceiro`, `encaminhada`, `diagnostico`, `reservado` (dinheiro e dado de outra pessoa; puxa as vizinhas, como o íntimo) e `nao_e_nome` (partes de nome da lista de terceiros que são palavras comuns), cada uma com expressões regulares.

Sem `terceiros.txt` ou `sensiveis.json` na pasta privada (ou com alguma dessas listas vazia) a rodada para antes de chamar o modelo. `--pasta` e `--perfil` dentro do repositório são recusados.

Tirar o `--com-whatsapp` mantém as entradas já gravadas: para isso, remova de `voz/regras.jsonl` e de `ideias/da-voz.jsonl` as entradas com prova de origem `zap`.

`python3 -m scripts.aprender seca --com-whatsapp` mostra, sem chamar modelo, quantos trechos iriam, quantos foram barrados e por quê, e a estimativa de tokens.

Conversas com agentes:

- sessão de worker que abriu dado do WhatsApp fica fora inteira, por regra, sem lista;
- da sessão do chief entra apenas texto digitado pelo dono, filtrado igual ao WhatsApp.

## Trava de commit

O gancho `.githooks/commit-msg` recusa, em branch que altera `scripts/aprender`, linha ou mensagem que repita trecho das conversas, nome de `terceiros.txt` ou termo da chave `das_conversas` de `sensiveis.json`. Onde a pasta privada existe, arquivo que falte (`sensiveis.json` com `das_conversas`, `terceiros.txt`, `bruto/whatsapp.jsonl`, `bruto/ia.jsonl`, `bruto/lavish.jsonl`) recusa o commit. Sem a pasta privada ou sem Python 3.11, o commit passa e o gancho avisa que não conferiu.

No diff, na mensagem do commit e no corpo da PR, cada sequência que coincide com uma conversa continua proibida até que a trava a encontre nos arquivos de texto da `main` publicada ou do head publicado da única PR aberta do ramo neste repositório. Para o que falta na `main`, o `gh` consulta o ramo no GitHub e exige que a PR e a referência pública concordem sobre repositório, ramo e SHA. A busca das sequências é local, nunca no HEAD não enviado. Sem confirmação, sem ramo ou em fork, não vale a exceção da PR. Quando falta o commit confirmado, a trava tenta buscar aquele SHA uma vez em um repositório temporário, direto do GitHub oficial. Se a leitura falhar, ela recusa a publicação e orienta atualizar o clone com `git fetch`. Nomes e vocabulário privado continuam proibidos mesmo quando já publicados.

Para desligar só esta trava neste clone (religue com `--unset`):

```
git config aprender.travaVazamento false
```

Antes de publicar o corpo de uma PR de atenção ALTA, confira-o à mão; nada chama este modo sozinho:

```
python3 -m scripts.aprender.vazamento --tudo-que-sobe --corpo-pr <arquivo com o corpo>
```

Ele exige o modelo da PR preenchido (com o cartão `Para decidir` no topo, ou o anterior a ele), com a seção `Prova real` e o `Head:` do commit atual. Com o cartão, aplica as mesmas regras dele que o check `Registro da PR` (`scripts/freios/cartao_da_pr.py`), e ainda exige `Atenção` ALTA e recusa `Door` ou `Blast Radius` repetidos num subtítulo do cartão. O modelo anterior, sem cartão, continua aceito. Prova parcial (`BLOQUEADA-parcial`) passa aqui, mas não nesse check. Só o campo de atenção e o título dessa seção deixam de contar como frase das conversas; as listas de nomes e de vocabulário valem para o corpo inteiro.

Na recusa, esse modo não mostra conteúdo nem nome de arquivo. Cada linha diz a origem e o número da linha:

| Origem | O que fazer |
| --- | --- |
| `diff, arquivo N` | reescrever a linha; `git ls-files --full-name :/ \| sed -n 'Np'` diz qual é o arquivo |
| `texto livre` | reescrever a linha |
| `campo do modelo` | conferir o valor; o aviso não diz se o termo coincidiu no rótulo ou no valor |
| `título fixo` | interromper a publicação e levar ao chief: reescrever não resolve e não há dispensa |
| `origem não classificada` | interromper a publicação |

## Desligar

Para interromper a rotina, execute:

```
rm -f ~/.config/systemd/user/coletor-diario.service.d/voz.conf && systemctl --user daemon-reload && systemctl --user stop voz-diaria.service
```

## Ligar

```
git -C ~/home-repo worktree add --detach ~/worktrees/home-repo-voz-rotina <commit revisado>
cp scripts/aprender/voz-diaria.service ~/.config/systemd/user/
install -D scripts/aprender/depois-da-coleta.conf ~/.config/systemd/user/coletor-diario.service.d/voz.conf
systemctl --user daemon-reload
```

## Caderno dos posts

`python -m scripts.aprender.caderno` junta em `persona/posts/caderno.jsonl` cada decisão dele no app (aprovou, recusou, mudança): a versão e o texto exato, a nota, o que o check tinha dito antes dela e as visualizações com 1, 3 e 24 horas. Não usa IA nem rede. A linha já escrita guarda o texto daquela hora, mesmo que o post mude depois. Leitura que não aconteceu fica vazia, nunca zero.

- `--tabela` mostra o caderno; `--regras` mostra as regras vivas de `persona/retro-perfil/regras.jsonl` e as últimas decisões, com o selo que a spec do post leva.
- `--marcar FAMILIA POST [POST...]` diz que os posts são a mesma mensagem com outras palavras; sem marca, a família é o próprio post. `--familias` compara as formas publicadas, cada uma com a anterior: só na mesma faixa de hora, com 2 dias ou mais entre elas e com a leitura de 24 h das duas. Menos de 4 vezes de diferença conta como empate: em 144 posts dele, um par qualquer já difere 2,1 vezes na mediana, e um em cada cinco passa de 4,3. Uma família é pista, não regra.
- O que o check disse vem de `persona/posts/checks.jsonl`, que o check de escrita preenche em todo post. Ele acha a pasta pela chave `caderno_dos_posts` do `config.json` pessoal; sem a chave ou sem a pasta, não grava nada.
- Na VPS, `posts-caderno.path` roda o comando quando ele decide, quando um post sai e quando chega uma leitura.

## Página "Seu dia"

`python3 -m scripts.aprender.seu_dia montar` escreve em `persona/seu-dia/AAAA-MM-DD.json` até 3 posts em inglês com tradução (`ideias`) e até 3 propostas de regra (`aprendi`), sem tocar nas outras chaves do arquivo. O modelo tem teto de tokens próprio, separado da leitura diária. A rodada diária com `--com-wispr` chama o `montar` sozinha e avisa quando o dia fica sem ideia; a ideia mostrada num dia não volta no outro, e a que está nos dois bancos com o mesmo id entra uma vez só (descartada num, não volta pelo outro).

Pela D123, tudo dele pode virar ideia; o cartão diz quando ela veio de uma conversa dele no WhatsApp, com a data. A data da «Fonte» é a do registro de onde a ideia saiu. Saúde, dinheiro, cliente e assunto íntimo ficam fora por três travas (`fora_do_post.py` na entrada, o pedido ao modelo e o mesmo filtro na resposta): na dúvida, o assunto não vira post.

A página responde com `guardar <id>` (entra como rascunho na fila de `scripts.posts_x`, sem aprovar nem agendar), `descartar <id>`, `sim <id>` e `nao <id>`. Só o `sim` numa regra de voz muda o `perfil.md`.

## Ditados do Wispr

A opção `--com-wispr` acrescenta os arquivos `ficaram-*.jsonl` de `persona/wispr`. Antes de qualquer envio, `ditado.py` filtra de novo (padrões em `persona/ditado.json`) e ignora os ids de `apagados.txt`. O limite é de 3 lotes por dia, sob o teto de tokens da leitura. O resultado são regras propostas em "Seu dia", fora da proposta semanal do perfil. A cópia dos aparelhos roda antes, e aparelho desligado não interrompe nada.
