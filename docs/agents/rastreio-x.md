# Rastreio do X no «Seu dia»

O coletor diário lê o total da própria conta em `GET /2/users/me?user.fields=public_metrics` com o login de leitura que já usa. Guarda a primeira leitura válida do dia de Fortaleza em `~/video-dados/persona/bruto/x-seguidores.jsonl`. O resumo usa a diferença líquida entre totais medidos em dias exatos (ontem e sete dias atrás). Sem as duas pontas, mostra «sem leitura», nunca zero presumido.

## Cota e ativação

- O total diário já entra na rodada existente de `python3 -m scripts.coletor`, sem agendamento novo. Cada tentativa reserva 10 unidades do teto local (US$ 0,010 pelo preço público padrão de leitura de usuário). Até 31 leituras custam US$ 0,31 sem desconto; refazer uma tentativa que falhou usa a mesma cota. De hora em hora seriam até 744 leituras e US$ 7,44 em 31 dias; não é necessário e não está habilitado.
- Para a janela de posts com cerca de 1h, o chief pode usar `python3 -m scripts.coletor --x-uma-hora` nos primeiros cinco minutos da hora. É uma leitura separada, com a mesma trava e os mesmos tetos do coletor. Cada post próprio retornado usa uma unidade de cota. Pelo [preço público do X](https://docs.x.com/x-api/getting-started/pricing), o endpoint custa US$ 0,001 por post se cumprir as condições de leitura própria (ou US$ 0,005 na tarifa padrão); conte até uma leitura extra por post, antes de eventuais descontos. Não há timer novo. Se a hora não rodou, não há como reconstruir o número de 1h.
- `bruto/x-medicoes.jsonl` é a série privada. O coletor guarda a hora real de cada leitura e a idade inteira do post; `1h` significa de 1h a 2h05, `24h` de 24h a 50h e `7d` de 7d a 8d02. Números lidos mais tarde ficam com outra marca. O X pode omitir métricas privadas: campo ausente não é zero.

## Como ler o retrato

Em `/coletor/dia`, a linha diária usa os posts **medidos naquele dia na janela de 24h**. É uma comparação pela idade do post, não o total de visualizações ou cliques da conta naquele dia. O denominador ao lado de cada número mostra quantos posts tiveram leitura. O retrato de sete dias usa a mesma janela de idade e mostra medianas por post e quantos casos entraram, também para cliques. Menos de oito casos são pista. A meta de trocar visualizações em replies por visualizações em posts fora de reply é acompanhada nas duas somas, não atribuída a uma publicação isolada.

Tipo é um grupo por publicação: reply, quote, fio (raiz e partes próprias encontradas), vídeo avulso, ou post. As novas leituras usam as referências e metadados da API; registro antigo sem esses campos pode ficar no tipo registrado na época. Tamanho é em caracteres e horário é o da publicação em Fortaleza. Para assunto, usa a primeira hashtag ou «Sem rótulo». Para abertura, distingue pergunta, lista e «Afirmação / outra». O chief pode refinar ambos no arquivo privado `~/video-dados/persona/x-rotulos.json`, com formato `{"x:123": {"assunto": "Exemplo fictício", "abertura": "Demonstração"}}`. Não mexe no ranking ou nas ideias.

## Sininho: uma só leitura, feita pelo outro leitor

Este retrato nunca abre o X no navegador. Consome `persona/bruto/x-notificacoes.jsonl` do leitor compartilhado, com uma linha JSON por evento e campos `tipo`, `id` estável e `data` do evento em ISO 8601 com fuso. Só considera `tipo: "seguidor"`. O retrato descarta nomes e links de perfis, deduplica avisos pelo ID e põe as publicações da mesma hora ao lado. Compara os avisos individuais entre os horários de duas leituras do total com o saldo líquido da API. Grupos sem eventos individuais verificáveis não entram: a soma pode divergir por agrupamentos, avisos ausentes ou deixadas de seguir. **Coincidência no tempo não diz qual post trouxe um seguidor.**

Antes de ligar uma rotina, preserve a prova da primeira leitura autorizada sobre o contador de não lidas e confirme o caminho privado do arquivo. Não abra o sininho uma segunda vez para verificar este retrato.
