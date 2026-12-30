## Pergunta

Qual aparência facilita leitura e resposta em tela pequena?

Pedido da issue: ao menos três versões navegáveis testadas pelo dono e uma escolhida, com o protótipo em ramo próprio. Esta etapa entrega as versões; o teste e a escolha são do dono.

## Método

1. Identificação da tela. O repositório não usa o nome "feed vertical". A inferência é a aba Responder, a lista vertical em que se lê um post e se edita a resposta: cartão em `scripts/posts_x/telas/responder.mjs:52`, bloco de resposta em `scripts/posts_x/telas/responder.mjs:36`, lista em `scripts/posts_x/telas/responder.mjs:65`, rolagem em `scripts/posts_x/telas/responder.css:5`. Alternativas descartadas: Posts também rola (`scripts/posts_x/telas/app.css:12`), mas o campo de texto é para notas (`scripts/posts_x/telas/folhas.mjs:168`); Decisões mostra uma decisão por tela (`docs/decisoes.md:3`); `scripts/posts_x/revisar.html:18` desliza na horizontal.

2. Referência. Os arquivos reais da tela, no commit 6598c3b5728f8ceb0527807dd91b7843fa56b9de, foram copiados para uma pasta temporária e servidos em loopback com cinco itens inventados.

3. Protótipo. Um HTML offline com os mesmos cinco itens. A versão 0 é uma referência simplificada da tela atual. As outras diferem na estrutura: A expande a resposta no lugar; B encaixa um post por tela com a resposta no pé; C usa balões e um compositor único fixo no pé.

4. Medição a 390x844 e 320x568 com agent-browser 0.27 e Chromium: rolagem, posts inteiros na abertura, visibilidade da ação, alvos menores que 44 px e rolagem horizontal. Depois, percurso de editar, abrir (simulado), Postei, Desfazer, Não serve, Desfazer, texto vazio e troca de versão. Foram feitas capturas de tela para conferência visual; elas não acompanham este material.

## Comandos

Os scripts abaixo ficaram numa pasta temporária, com o protótipo salvo como `prototipo.html`.

```bash
mkdir -p $TMPDIR/p1132/atual
cp -r scripts/posts_x/telas/* $TMPDIR/p1132/atual/
cd $TMPDIR/p1132
# imagem de teste: um PNG liso de 640x360 em atual/responder/img/a.png
# (o comando que gerou essa imagem não foi guardado)
node dados.mjs
bash medir.sh
bash percurso.sh
# extra.js: agent-browser eval na versão B, nos dois tamanhos
```

### dados.mjs

```js
import fs from "node:fs";
const s = fs.readFileSync("prototipo.html", "utf8");
const D = eval(s.match(/const DADOS = (\[[\s\S]*?\n\]);/)[1]);
const p = (autor, nome, texto) => ({ autor, nome, texto, foto: "", imagens: [], video: "" });
const itens = D.map((d, i) => ({ ...p(d.autor, d.nome, d.texto), id: d.id, link: "https://x.com/exemplo/status/" + (i + 1), resposta_a: "", imagens: d.imagem ? ["a.png"] : [], citado: d.citado ? p("nina_amostra", "Nina Amostra", d.citado) : null, acima: d.acima ? p("dono_teste", "Dono Teste", d.acima) : null, responderam: !!d.acima, publicado_em: new Date(Date.now() - 36e5).toISOString(), rascunhos: d.r, abertos: [] }));
fs.writeFileSync("atual/responder.json", JSON.stringify({ itens, falha: false, pendentes: [] }));
```

### medir.js

```js
(() => { const H = innerHeight, r = (e) => e.getBoundingClientRect(), q = (s, p = document) => [...p.querySelectorAll(s)];
const box = document.querySelector("#tela") || document.querySelector("#app"); box.scrollTop = 0;
const cards = q("article").map((a) => { const b = a.querySelector(".abrir,.copiar"); return { telas: +(r(a).height / H).toFixed(2), ateAcao: b ? Math.round(r(b).bottom - r(a).top) : null }; });
const vis = q("button,a,textarea").filter((e) => r(e).width);
return JSON.stringify({ tela: innerWidth + "x" + H, area: box.clientHeight, rolagemTotal: +(box.scrollHeight / box.clientHeight).toFixed(2), cards,
 inteirosNaAbertura: q("article").filter((a) => r(a).top >= r(box).top - 1 && r(a).bottom <= r(box).bottom + 1).length,
 acaoVisivelNaAbertura: q(".abrir,.copiar").some((b) => r(b).top >= 0 && r(b).bottom <= H),
 horizontal: Math.max(document.documentElement.scrollWidth, box.scrollWidth) - innerWidth,
 menores44: vis.filter((e) => r(e).height < 43.5 || r(e).width < 43.5).map((e) => (e.className || e.tagName) + " " + Math.round(r(e).width) + "x" + Math.round(r(e).height)),
 fontes: [...new Set(q(".dele,.texto,textarea,.quem,.como,.selo,.conta").map((e) => (e.className || e.tagName) + "=" + getComputedStyle(e).fontSize))] }); })()
```

### medir.sh

```bash
python3 -m http.server 8132 --bind 127.0.0.1 >pedidos.log 2>&1 & S=$!; sleep 1
U=http://127.0.0.1:8132
for t in "390 844" "320 568"; do set -- $t
 for p in atual/responder.html "prototipo.html?variant=0" "prototipo.html?variant=A" "prototipo.html?variant=B" "prototipo.html?variant=C"; do
  agent-browser open "$U/$p" >/dev/null; agent-browser set viewport $1 $2 >/dev/null; agent-browser reload >/dev/null; sleep .4
  echo "== $p"; agent-browser eval "$(cat medir.js)"; agent-browser errors
  n=$(echo $p | tr -c 'A-Za-z0-9' _); agent-browser screenshot $PWD/$n$1.png >/dev/null
 done; done
kill $S
```

### percurso.js

```js
(async () => { const $ = (s) => document.querySelector(s), out = {}, n = () => document.querySelectorAll("article").length, espera = () => new Promise((r) => setTimeout(r, 60));
const toca = async (s) => { const e = $(s), b = e.getBoundingClientRect(); const topo = document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2); if (!e.contains(topo)) out.coberto = (out.coberto || []).concat(s); e.click(); await espera(); };
const digita = (t) => { const a = $("textarea"); a.value = t; a.dispatchEvent(new Event("input", { bubbles: true })); };
await espera(); digita('Editado <b>&"x'); out.injetou = !!document.querySelector("article b b, textarea b");
await toca('[data-a="abrir"]'); out.apareceuPostei = !!$('[data-a="postei"]'); out.editado = $("textarea").value;
await toca('[data-a="postei"]'); out.aposPostei = n(); await toca("[data-desfazer]"); out.desfeito = n(); out.textoVolta = $("textarea").value;
await toca('[data-a="nao"]'); out.aposNao = n(); await toca("[data-desfazer]"); out.desfeito2 = n();
digita(""); await toca('[data-a="abrir"]'); out.vazio = $("#aviso").textContent; digita("Guardado");
const antes = location.search; const vistas = []; for (let i = 0; i < 4; i++) { document.body.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true })); vistas.push($("#barra span").textContent[0]); } out.vistas = vistas.join("");
return JSON.stringify({ ...out, volta: antes === location.search || antes + location.search, preservado: $("textarea").value }); })()
```

### percurso.sh

```bash
python3 -m http.server 8133 --bind 127.0.0.1 >pedidos2.log 2>&1 & S=$!; sleep 1
for t in "390 844" "320 568"; do set -- $t; for v in A B C; do
 agent-browser open "http://127.0.0.1:8133/prototipo.html?variant=$v" >/dev/null; agent-browser set viewport $1 $2 >/dev/null; agent-browser reload >/dev/null
 echo "== $v $1x$2"; agent-browser eval "$(cat percurso.js)"; agent-browser errors; agent-browser errors --clear >/dev/null
done; done
echo "== teclas reais, setas e campo"; agent-browser open "http://127.0.0.1:8133/prototipo.html?variant=A" >/dev/null; agent-browser press ArrowRight >/dev/null; agent-browser get text "#barra span"; agent-browser click "[data-ir='1']" >/dev/null; agent-browser get text "#barra span"
agent-browser click "#pe textarea" >/dev/null; agent-browser press ArrowLeft >/dev/null; agent-browser get text "#barra span"
echo "== file://"; agent-browser --allow-file-access open "file://$PWD/prototipo.html" >/dev/null; agent-browser click "[data-ir='1']" >/dev/null; agent-browser get text "#barra span"; agent-browser errors
kill $S; echo "== pedidos"; grep -o '"GET [^"]*"' pedidos2.log | sort | uniq -c
grep -nE 'https?://|src=|@import|url\(|fetch' prototipo.html || echo "sem endereço externo"
```

### extra.js

```js
(async () => { const t = document.querySelector("#tela"), H = t.clientHeight; t.scrollTop = 2 * H - 60; await new Promise((r) => setTimeout(r, 700));
const a = [...document.querySelectorAll("article")][2], l = a.querySelector(".ler"), x = a.querySelector("textarea"); const encaixe = t.scrollTop / H, m = { leitura: l.clientHeight, conteudo: l.scrollHeight, rascunhoVisivel: x.clientHeight, rascunhoTotal: x.scrollHeight };
a.querySelector("[data-tipo=quote]").click(); const q = document.querySelectorAll("article")[2].querySelector(".abrir").textContent;
const lum = (h) => { const c = [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255).map((n) => n <= .03928 ? n / 12.92 : ((n + .055) / 1.055) ** 2.4); return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]; };
const k = (p, f) => { const [m, n] = [lum(p), lum(f)].sort((u, w) => w - u); return +((m + .05) / (n + .05)).toFixed(2); };
return JSON.stringify({ encaixe, ...m, quote: q, posicaoAposTroca: t.scrollTop / H, contraste: { apoioNoVerde: k("#4a4a4a", "#ddf1e8"), marcaNoVerde: k("#00754e", "#ddf1e8"), brancoNaMarca: k("#ffffff", "#00754e"), apoioNoCinza: k("#4a4a4a", "#edf1ef") } }); })()
```

## Dados e saída bruta

Os cinco itens inventados estão em `DADOS`, dentro de `prototipo.html`.

### medir.sh

Saída condensada na coleta: campos variáveis, um caso por linha. Em `cards`, cada par é altura em telas / distância em px do topo do cartão ao fim do primeiro botão de ação. `horizontal` foi 0 e `menores44` foi `[]` em todos os casos.

```
390x844
atual area 800 rolagemTotal 3.95 cards .71/526 .54/381 .98/496 .81/584 .63/464 inteiros 1 acaoVisivel true
0     area 800 rolagemTotal 2.77 cards .47/379 .36/287 .79/453 .58/471 .42/341 inteiros 2 acaoVisivel true
A     area 800 rolagemTotal 1.18 cards .49/399 .15/null .18/null .18/null .12/null inteiros 3 acaoVisivel true
B     area 800 rolagemTotal 5    cards .95/790 (os cinco) inteiros 1 acaoVisivel true
C     area 572 rolagemTotal 3.12 cards .41 .26 .57 .49 .39 (ateAcao null) inteiros 2 acaoVisivel true
320x568
atual area 524 rolagemTotal 6.26 cards 1.09/549 .83/402 1.54/542 1.17/568 1.02/507 inteiros 0 acaoVisivel false
0     area 524 rolagemTotal 4.59 cards .78/427 .57/308 1.27/498 .9/495 .71/385 inteiros 1 acaoVisivel true
A     area 524 rolagemTotal 2.05 cards .81/447 .26/null .3/null .3/null .22/null inteiros 1 acaoVisivel true
B     area 524 rolagemTotal 5    cards .92/514 (os cinco) inteiros 1 acaoVisivel true
C     area 296 rolagemTotal 7.14 cards .81 .43 1.01 .81 .66 (ateAcao null) inteiros 0 acaoVisivel true
```

### percurso.sh

Rodada final. Resultado igual em A, B e C nos dois tamanhos, exceto `vistas`.

```
{"injetou":false,"apareceuPostei":true,"editado":"Editado <b>&\"x","aposPostei":4,"desfeito":5,"textoVolta":"Editado <b>&\"x","aposNao":4,"desfeito2":5,"vazio":"Escreva algo antes de abrir o X.","vistas":"BC0A","volta":true,"preservado":"Guardado"}
vistas: A=BC0A, B=C0AB, C=0ABC. Nenhum erro de página. Campo "coberto" ausente: nenhum botão testado estava encoberto.
teclas reais: A, → "B · Um por tela"; clique na seta "C · Conversa"; ← dentro do campo continua "C · Conversa"
file://: a seta mudou de A para "B · Um por tela", sem erro
pedidos: só GET /prototipo.html (A 5, B 4, C 4); "sem endereço externo"
```

### extra.js

Post longo na versão B.

```
390x844 encaixe 2 leitura 597 conteudo 597 rascunhoVisivel 87 rascunhoTotal 111 quote "Copiar e abrir" posicaoAposTroca 2
320x568 encaixe 2 leitura 321 conteudo 463 rascunhoVisivel 87 rascunhoTotal 159 quote "Copiar e abrir" posicaoAposTroca 2
contraste: apoio no verde 7.52, marca no verde 4.88, branco na marca 5.75, apoio no cinza 7.78
```

### Falhas corrigidas durante o teste

- A primeira rodada do percurso deu 4 erros por execução: o script disparava a tecla em `document`, que não tem `closest`, e a troca de versão não era testada. Passou a disparar em `body`.
- Havia um pedido de `/favicon.ico`; um ícone vazio embutido o eliminou. As medidas de `medir.sh` são anteriores a essa linha, que não muda o layout.
- `extra.js` media depois de a tela ser redesenhada e devolvia zeros; passou a medir antes.

## Resultado

O primeiro número é a 390x844 e o segundo a 320x568.

| Medida | Tela real | 0: Referência simplificada | A: Lista compacta | B: Um por tela | C: Conversa |
|---|---|---|---|---|---|
| Rolagem total, em alturas da área que rola | 3,95 / 6,26 | 2,77 / 4,59 | 1,18 / 2,05 | 5 / 5 | 3,12 / 7,14 |
| Área que rola, em px | 800 / 524 | 800 / 524 | 800 / 524 | 800 / 524 | 572 / 296 |
| Posts inteiros na abertura | 1 / 0 | 2 / 1 | 3 / 1 | 1 / 1 | 2 / 0 |
| Ação principal visível na abertura | sim / não | sim / sim | sim / sim | sim / sim | sim / sim |

Recomendação: A, lista compacta. Teve a menor rolagem nos dois tamanhos e mantém o post junto da resposta. Custo: responder um item recolhido pede um toque a mais, para abri-lo.

B tem a maior letra de leitura (21 px) e a ação sempre no pé. A 320 px, o post longo e o rascunho rolam cada um na sua caixa.

C mostra bem quem disse o quê, mas repete o rascunho no balão e no campo e deixa só 296 px de leitura a 320x568.

O percurso funcionou nas três versões, nos dois tamanhos, sem rolagem horizontal e sem alvo de toque menor que 44 px.

A escolha é do dono, depois de testar no celular. Abra `prototipo.html` e troque de versão pelas setas do topo. Uma mistura também serve, por exemplo a lista da A com a letra da B.

Para quem implementar depois da escolha: os pontos de mudança são `cartao`, `bloco` e `cartoes` em `scripts/posts_x/telas/responder.mjs` e o arquivo `scripts/posts_x/telas/responder.css`. O protótipo é descartável; reescreva a versão escolhida e confira com `scripts/posts_x/test_tela_responder.py`.

## Limites

- A tela foi inferida. Se "feed vertical" for outra, as versões precisam ser refeitas para ela.
- Nenhuma pessoa testou. O critério da issue só se cumpre com o teste e a escolha do dono.
- Chromium, sem o WebKit do iPhone, sem teclado virtual e sem toque físico. O teclado aberto pode mudar o resultado, sobretudo em B e C, com a resposta no pé.
- No percurso, cliques e digitação foram disparados por script. Só as setas e teclas citadas foram ações do navegador.
- A barra de rolagem do Chromium ocupou cerca de 15 px da largura.
- O protótipo usa a fonte do sistema e omite as abas, "Ver a escrita" e "Ver o post no X". Parte da diferença para a tela real vem disso; a versão 0 é a comparação mais justa.
- "Copiar e abrir" é simulado e não copia. Na tela real são dois passos.
- `injetou:false` prova pouco, porque o texto de teste foi lido dentro do campo. O escape foi conferido só no código.
- São cinco itens inventados; uma lista longa não foi medida. O número de toques foi deduzido do layout, sem cronometrar.
- A saída de `medir.sh` está condensada, não literal.
- A conferência de vazamento do repositório não pôde rodar aqui por falta da configuração privada. As de segredo e de campo reservado aceitaram o HTML.
