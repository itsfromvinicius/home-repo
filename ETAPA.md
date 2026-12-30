## Pergunta

Qual acabamento da tela de Decisões (`scripts/decisoes`) permite ler, entender e responder mais rápido no celular, com uma decisão por tela?

Pedido: três versões navegáveis, com dados fictícios, a partir da tela atual; contexto e recomendação antes das opções; pular não vota; dá para voltar; áudio ou texto livre como resposta; fotos em 390x844; uma recomendação.

## Método

1. Leitura do código da tela atual e das issues públicas relacionadas: https://github.com/itsfromvinicius/home-repo/issues/1127, https://github.com/itsfromvinicius/home-repo/issues/1024, https://github.com/itsfromvinicius/home-repo/issues/930 e https://github.com/itsfromvinicius/home-repo/issues/1132 (outra tela, não é duplicata).
2. Referência: a página real rodou pelo ensaio do repositório, com quatro perguntas inventadas, estado temporário e porta local. Foi medida e fotografada.
3. Protótipo: um HTML único, sem dependências, rede, armazenamento ou microfone, com as mesmas quatro decisões em três estruturas:
   - A, Ficha: uma coluna na ordem da leitura, com a recomendação em caixa destacada.
   - B, Trilha: paradas tocáveis no topo, passos ligados (O que houve, O que recomendo, Se der errado) e respostas presas embaixo.
   - C, Conversa: contexto em balões antes da pergunta, textos comparados dentro dos botões e campo de texto sempre aberto.
4. Teste no Chromium sem janela, controlado por CDP, com eventos de toque por coordenada e texto inserido por CDP, em 390x844 e 390x664.
5. Medidas iguais para a tela atual e as versões: palavras visíveis antes da primeira opção, rolagem, posição das opções, alvos menores que 44 px e estouro lateral.

## Comandos

Referência, com `bash atual.sh > atual.txt`:

```sh
export PYTHONDONTWRITEBYTECODE=1
cd /home/runner/work/home-repo/home-repo
E=$(mktemp -d "$TMPDIR/ensaio-XXXX")
python3 -m scripts.decisoes_ensaio --pasta "$E" --perguntas /tmp/evidence/perguntas --porta 18458 & P=$!
trap 'kill $P; wait $P 2>/dev/null; echo "servidor parado"; rm -rf "$E"' EXIT
sleep 3
node /tmp/evidence/atual.mjs
grep -c . "$E"/decisions.jsonl; tail -n +5 "$E"/decisions.jsonl
```

Protótipo, repetido após cada conserto:

```sh
node teste.mjs > teste.txt
python3 junta.py
```

`junta.py` só monta fotos lado a lado. Chromium iniciado pelo auxiliar com:

```sh
/usr/bin/chromium --headless=new --no-sandbox --disable-gpu --disable-dev-shm-usage --no-first-run --remote-debugging-port=0 --user-data-dir=<perfil temporário> about:blank
```

Os scripts Node descartáveis não estão transcritos aqui. Roteiro de `teste.mjs`, em cada versão:
1. Medir as quatro decisões nas duas alturas, com e sem recibo.
2. Conferir no DOM que projeto, contexto, recomendação e motivo vêm antes da primeira opção.
3. Arrastar nas quatro direções; tocar Pular.
4. Tocar duas vezes rápido em Contratar, esperar, tocar de novo.
5. Voltar; Manter e seguir.
6. Enviar o texto `<img src=x onerror="window.furo=1"> & prefiro outra`.
7. Gravar, Parar, Enviar áudio.
8. Conferir o fim; Retomar; responder a última.
9. Trocar o gasto aprovado por texto.
10. Trocar pelo recibo; armar o gasto e sair; armar e esperar 8,3 s.
11. Na B, tocar na parada 4.
12. Medir um contexto repetido quatro vezes em 390x664 e a trilha com oito paradas.

## Dados e saída bruta

## Perguntas inventadas usadas na referência

```json
{"pergunta":"Qual horário o site mostra no feriado?","opcoes":[{"nome":"Das 8h às 12h"},{"nome":"Fechado"},{"nome":"Horário normal"}],"recomendada":"Das 8h às 12h","motivo":"foi o horário do último feriado","se_errar":"Dá para mudar a qualquer hora.","saber":"Sexta é feriado. O site ainda mostra o horário comum e três clientes já perguntaram.","visual":{"tipo":"numeros","legenda":"Dúvidas desde segunda","itens":[{"valor":"3","nome":"clientes perguntaram"}]}}
{"pergunta":"Contratar o envio de e-mails pago?","tipo":"gasto","efeito":"Gasta R$ 49 por mês, a partir de hoje.","opcoes":[{"nome":"Contratar","aprova":true},{"nome":"Ficar no grátis","nada":true}],"recomendada":"Contratar","motivo":"o grátis para em 300 por dia","se_errar":"Dá para cancelar, mas o mês pago não volta.","saber":"O convite de sábado vai para 480 pessoas. O plano grátis envia só 300 por dia.","visual":{"tipo":"numeros","legenda":"E-mails em um dia","itens":[{"valor":"300","nome":"o grátis envia"},{"valor":"480","nome":"o convite precisa"}]}}
{"pergunta":"Qual mensagem avisa que a bicicleta ficou pronta?","opcoes":[{"nome":"Curta","texto":"Sua bicicleta está pronta. Retire até 18h."},{"nome":"Detalhada","texto":"Sua bicicleta está pronta. Trocamos a corrente e ajustamos os freios. Retire até 18h."}],"recomendada":"Detalhada","motivo":"evita a ligação perguntando o que foi feito","se_errar":"Dá para trocar o texto no próximo aviso.","saber":"Metade dos clientes liga depois do aviso para saber o que foi consertado."}
{"pergunta":"Quando abrir a inscrição da horta?","opcoes":[{"nome":"Segunda"},{"nome":"Só em março"}],"recomendada":"Segunda","motivo":"já há canteiros para a primeira turma","se_errar":"Dá para fechar a inscrição no mesmo dia.","saber":"A primeira turma precisa de 5 canteiros. Seis já estão prontos e 14 famílias pediram vaga.","visual":{"tipo":"placar","legenda":"Canteiros prontos","feito":6,"total":8,"precisa":5}}
```

## Medidas, todas as linhas

Transcritas do JSON em forma compacta. Colunas: palavras antes das opções / rolagem em px / topo da primeira opção / fim da última opção. Em todas as linhas: `opcoes_sem_rolar: true`, `alvos_menores_44: []`, `estouro_x: false`. `r` = com recibo da resposta anterior. As versões incluem a barra de 48 px do protótipo; a tela atual não.

```text
atual 1@844 13/0/551/751   1@664 13/0/422/581
atual 2@844 27/0/542/730   2@664 27/0/412/561
atual 3@844 22/0/626/730   3@664 22/0/487/581
atual 4@844 14/0/542/730   4@664 14/0/424/581

A1@844 48/0/516/653   A1@664 48/0/369/484
A2@844 64/0/548/682   A2@664 64/0/375/481
A2r@844 70/0/606/740  A2r@664 70/0/429/535
A3@844 68/0/574/692   A3@664 68/0/480/528
A3r@844 71/0/632/750  A3r@664 71/0/534/582
A4@844 51/0/487/621   A4@664 51/0/369/417
A4r@844 54/0/545/679  A4r@664 54/0/423/471

B1@844 53/0/673/796   B1@664 53/0/502/616
B2@844 69/0/679/796   B2@664 69/0/511/616
B2r@844 74/0/679/796  B2r@664 74/0/511/616
B3@844 73/0/679/796   B3@664 73/0/568/616
B3r@844 75/0/679/796  B3r@664 75/0/568/616
B4@844 56/0/679/796   B4@664 56/0/568/616
B4r@844 58/0/679/796  B4r@664 58/0/568/616

C1@844 46/0/570/730   C1@664 46/0/406/554
C2@844 62/0/595/699   C2@664 62/0/431/527
C2r@844 68/0/595/699  C2r@664 68/34/465/561
C3@844 43/0/558/730   C3@664 43/0/393/554
C3r@844 46/0/558/730  C3r@664 46/23/416/577
C4@844 49/0/626/730   C4@664 49/0/458/554
C4r@844 52/0/626/730  C4r@664 52/0/458/554

A2longo@664 112/0/499/605
B2longo@664 117/60/511/616
C2longo@664 110/105/536/632

A-fim_estouro false, B-fim_estouro false, C-fim_estouro false
```

## Fluxo da tela atual, saída bruta

```json
{"botoes":["Concluídos","Anotar","Das 8h às 12h","Fechado","Horário normal","Saber mais","Escrever","Não sei","Depois"],
"saber":"Sexta é feriado. O site ainda mostra o horário comum e três clientes já perguntaram.",
"depois_1_toque":["Contratar o envio de e-mails pago?","2 de 4","Das 8h às 12h\nSalva ✓",true],
"gasto_1":"Contratar\no grátis para em 300 por dia\nToque de novo para aprovar",
"gasto_2":["Contratar o envio de e-mails pago?","NÃO enviada: esta página não confere quem envia; gasto e aprovação só valem com --conversa. Toque de novo."],
"fim":"Recebido: Das 8h às 12h\n\nEstá tudo salvo. Pode fechar.\n\nVer as que deixei para depois (3)\nEncerrar\nSuas respostas\nQual horário o site mostra no feriado?\nDas 8h às 12h\nSalva 07:08\nTrocar"}
```

Campos recebidos por `/api/lista`: `motivo, se_errar, trava, tipo, efeito, id, versao, titulo, saber, opcoes, visual, recomendada, pagina, prazo, notas`.

Erros de console da referência: respostas 404 ou tipo recusado para `conversa.css`, `anexo.css`, `anexo.js` e `conversa.js`, que não são servidos no ensaio, e um 409 em `/api/responder`, a recusa do gasto mostrada acima.

## Provas do protótipo

`ok` em A, B e C:

```text
ordem, arrastar_nao_vota, pular_sem_voto, gasto_toque_duplo_rapido_nao_aprova,
gasto_segundo_toque_aprova, recibo_com_trocar, voltar_preserva, manter,
texto_gravado_e_escapado, audio_rotulado, audio_gravado, fim_conta, retomar,
tudo_respondido, texto_nao_aprova_gasto, trocar_pelo_recibo, sair_desarma, desarma_em_8s
```

Só na B: `trilha_escolhe: ok`. Total: 55 de 55.

```json
{"trilha8":{"paradas":8,"visivel":390,"conteudo":496},"troca_versao":["?variant=B","B"],"console":[],"rede":[]}
```

## Código conferido

- `scripts/decisoes/pagina.js:394`: as opções vêm antes do rodapé (`...feito, escolhas(d), rodape(d)`).
- `pagina.js:230`: o motivo fica dentro do botão recomendado.
- `pagina.js:335` e `:338`: o risco vem depois das opções e o contexto fica atrás de "Saber mais".
- `pagina.js:359` e `recursos.css:52`: "← Anterior" existe, mas só aparece no modo de anotar.
- `scripts/crew_decisoes.py:194-200`: o projeto não é enviado à tela, embora `repo` já esteja gravado.
- `crew_decisoes.py:222`: texto chega como comentário, sem aprovar.
- Tamanhos, com teto de 20.000 bytes: `pagina.js` 18.699 e `crew_decisoes.py` 19.041.

## Resultado

**Recomendação: B (Trilha).**

A favor:
- Mantém a navegação preferida pelo dono na #1024, com liberdade para escolher a próxima pendência.
- A última resposta termina na mesma altura nas quatro decisões (796 px na tela alta, 616 px na baixa).
- As quatro decisões cabem sem rolar nas duas alturas, e as puladas continuam visíveis na trilha.

Contra:
- É a versão com mais palavras antes das opções.
- Com um contexto quatro vezes maior em 390x664, o conteúdo rola 60 px e "Se der errado" fica escondido. Pede um limite de tamanho para o contexto.
- Com oito decisões, a trilha rola para o lado (496 px em 390 px).
- A recomendação se destaca menos que na A. Levar a caixa da A para a B parece promissor, mas não foi testado.

Só pelas medidas, a A leva pequena vantagem sobre a B: menos palavras antes das opções e nenhuma rolagem, mesmo com contexto longo. A C deixa o texto a um toque, mas rola na tela baixa quando há recibo.

Nas três, ler o contexto não custa toque; hoje custa dois (Saber mais e Fechar). Em troca, há cerca de 2 a 4 vezes mais palavras antes das opções. Para perguntas óbvias, a tela atual pode ser mais rápida.

Toques contados pelo fluxo: resposta recomendada 1 e gasto 2, em todas, inclusive na atual. A resposta por áudio leva 3 toques nas versões; a página atual não tem esse controle próprio.

Para uma implementação futura, não autorizada por esta etapa: `pagina.js` e `crew_decisoes.py` estão perto do teto, então a trilha pede arquivo novo. Falta enviar o projeto à tela, ter um contexto curto obrigatório e guardar áudio ou transcrição.

## Limites

- Nada aqui mede velocidade de leitura ou compreensão de uma pessoa. Só o uso pelo dono responde a pergunta.
- Testado apenas no Chromium. Sem iPhone físico, WebKit, teclado virtual, microfone real, leitor de tela ou letra ampliada.
- O áudio e a transcrição são simulados.
- As versões usam a fonte do sistema, não a Shantell da tela atual, e têm uma barra de protótipo de 48 px. A comparação de alturas com a tela atual é aproximada.
- A foto da tela atual mostra o recibo da resposta anterior; as das versões, não.
- Na C, as palavras da comparação de textos ficam dentro dos botões e não entram na contagem.
- Comparação de imagem ou vídeo não foi testada.
- Ficaram fora: Anotar, anexos, prazos, falhas de envio e "Não sei". "Pular" equivale ao "Depois" atual.
- O ensaio atual recusa aprovar gasto sem `--conversa`; por isso o segundo toque da referência não foi aprovado. O envio de texto na tela atual foi lido no código, não exercitado.
- O módulo externo de conversa não está no repositório, então não sei se ele grava áudio.
- Os scripts de teste estão descritos, não transcritos.
