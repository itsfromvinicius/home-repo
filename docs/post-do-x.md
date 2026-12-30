# Post do X: do pedido à lista do dono

Vale para post novo e para refazer um que voltou com nota.

## 1. A frase dele vem primeiro

Todo pedido de post abre com uma frase literal do dono sobre aquele assunto, com a fonte (nota, áudio, chat, data). O gancho nasce dela. Nota que ele deixou no post vale como frase. Siga a ordem das ideias da nota: ele quer o que pensa, não o relato do que o projeto fez.

Sem frase, o post espera: mande ao dono uma pergunta curta, por exemplo "o que você pensou quando viu isso?". Fato e número sustentam o gancho; quem o abre é a frase.

## 2. O pedido ao Neon

São três papéis fixos: quem recebe as notas do dono e monta o pedido, UM Neon escritor e UM Neon revisor. Só este comando chama os dois:

```bash
python -m scripts.aprender.papel escritor --post ID --pedido PEDIDO.md --nota NOTA.md
python -m scripts.aprender.papel revisor --post ID --pedido PEDIDO.md --nota NOTA.md --texto TEXTO.md
```

- **Fila:** cada papel tem uma vaga na máquina inteira. O segundo pedido espera o primeiro, por ordem de chegada; processo morto solta a vaga. O check de escrita usa a vaga do revisor.
- **Prioridade:** pedido de post em `mudando` (nota dele) passa na frente de quem espera; quem já está sendo atendido termina. Teste usa `--teste`: passa por último e não chama enquanto houver nota dele esperando.
- **Contexto limpo:** cada pedido é uma sessão nova, que recebe só as regras vivas, o gosto dele (o que aprovou e o que devolveu com motivo), o pedido e a nota. O comando junta as duas primeiras sozinho.
- **O revisor não vê rascunho anterior** nem o raciocínio do escritor. As versões velhas do mesmo post saem do gosto dele, e o comando recusa o pedido que traz uma delas.
- **Cota do Gemini acabou:** o comando avisa a hora da volta, espera e segue sozinho, sempre com o mesmo modelo. Enquanto espera, solta a vaga; na volta, junta de novo as regras e o gosto. O check de escrita não espera: sai com 2 e diz a hora.
- **Check de escrita:** rascunho passa só no código (`--so-codigo`). O Neon faz uma revisão inteira, no texto escolhido para o dono, com `--post ID`; depois, uma volta só nos lados que reprovaram ([a economia](video/escrita-post.md#a-economia-de-neon)).
- **O escritor confere o PEDIDO antes de chamar:** modelo com versão fora de `modelos-em-uso.json` (na pasta da persona) e fonte de fora em FATOS sem data (só o ano não vale) saem com 2, com a linha e o conserto.
- **Mesma linha devolvida duas vezes:** o escritor pede sozinho três opções só dela; o resto do texto fica letra por letra. Em pedido de três textos (`versoes`, `blocos`, `pt`, `sentido`, `imagens`), o formato de resposta continua o mesmo, e `--mostrar` imprime o pedido que o escritor recebe.
- **Leitor sem contexto:** antes do revisor, pode ler só o TEXTO. `posts/leitor.json` na pasta da persona: `{"modo": "desligado"}` (igual a não ter o arquivo), `anota` (grava em `posts/leitor.jsonl`) ou `barra` (devolve `refaz`).
- **`refaz` vira pedido novo:** se o motivo for verdadeiro, escreva-o na nota e chame o escritor de novo. `--mostrar` imprime o pedido inteiro, sem gastar.

Para a spec, rode `python -m scripts.aprender.caderno --regras` e cole nela o selo: o check de escrita avisa quando ele falta ou quando o dono decidiu alguma coisa depois.

Pista ajuda na escolha do assunto e do fim do post. Ela nunca recusa um texto sozinha.

Um assunto por pedido, com estes campos:

```text
A PESSOA: uma só, com nome de função, e o que quebrou no trabalho dela agora
ESTRUTURA: uma das cinco da seção 3
FRASE DELE (literal, com a fonte):
FATOS (cada um conferido, com a fonte):
PROIBIDO AFIRMAR:
TRAVADAS (frases dele que ficam palavra por palavra):
FORMA: até 280 letras por parte, bloco de até 2 linhas no celular
FORMATO DA RESPOSTA:
```

Escreva para essa pessoa, por "you" no singular. Nunca para uma plateia: nada de "people", "everyone", "developers" nem conselho morno que sirva a qualquer um. Opinião firme em uma linha pode.

O pedido nunca proíbe nome de IA, empresa ou ferramenta. Até 26/12 proibia, e o post que comparava quatro IAs saiu sem dizer qual ganhou. Só nome de pessoa fica fora.

Número entra na escala de um dia: "90 loaves in a month" dão três ao dia, o que não espanta. Se não espanta quem faz isso todo dia, o fato não abre o post.

A opinião dele entra como afirmação dele, inteira, sem "I think" nem "In my view". A `unslop` e as regras de roteiro e legenda ficam fora do pedido: elas mandam cortar a atitude que ele quer.

Um pedido real, só na VPS: `~/video-dados/persona/posts/tres-2512/neon/t6.pedido.txt`. Os campos acima mandam: nele falta a FRASE DELE e sobram regras de roteiro.

## 3. Cinco estruturas

É a ordem das ideias que se copia, nunca a frase. Os exemplos são inventados; os reais ficam na VPS.

| Estrutura | Abre | Prova | Fecha |
|---|---|---|---|
| Suspeita testada | a desconfiança dele, dita sem filtro: "I thought the oven was lying to you about the heat" | o teste que ele fez, com o nome de cada coisa testada | a dúvida que sobrou |
| Pergunta que mede | um número da vida dela que ela nunca contou: "How long did your oven sit empty today?" | o número dele, que espanta | o que ele mudou |
| Dor com número | a cena irritante, com o tempo exato: "You know how annoying it is to wait 40m for one loaf" | o antes e o depois | o que não piorou |
| Bronca | o defeito que está acontecendo com ela: "Your timer is burning your bread" | por que acontece, em duas linhas | a atitude dele e "do you still...?" |
| Voto com nomes | quem ganhou, pelo nome | quantos concorreram, como ele julgou, o placar inteiro | a ressalva que enfraquece o dado |

As quatro primeiras saíram de posts que ele aprovou. "Voto com nomes" nasceu de uma nota dele num post que escondia os nomes, e ele ainda não julgou um post assim.

Lista de termos solta ficou fora: no teste de 26/12 o check a devolveu com quatro "não" de quatro, porque qualquer um assinaria.

## 4. O formato

| Formato | Quando serve |
|---|---|
| Texto sem imagem | uma coisa que aconteceu e se entende sem ver nada |
| Texto com imagem | dois ou mais números ou resultados que o olho compara numa olhada |
| Vídeo de 8 a 15 s | algo que se mexe ou muda; começa pelo resultado e funciona mudo |
| Thread | a prova só cabe numa segunda parte, e a primeira já vale sozinha |
| Artigo | passo a passo ou comparação que a pessoa vai querer guardar |

O «Seu dia» sugere um deles em cada ideia, com o motivo (`FORMATOS` em `scripts/aprender/seu_dia.py`). É ponto de partida: falta post dele medido em cada formato para provar.

## 5. Ele escolhe o gancho

O post chega com 2 ou 3 ganchos de ideias diferentes em "Trocar texto", o melhor já na frente. Mesma ideia com outras palavras conta como um. Todos passam pelos mesmos checks, porque ele pode escolher qualquer um.

## 6. Os checks

- `texto.problemas()` de `scripts/posts_x/texto.py` volta vazio (o arquivo chega à `main` com a [PR 590](https://github.com/vinicius928e8r84/home-repo/pull/590)).
- O [check de escrita](video/escrita.md) roda com `--tipo post --idioma en --spec ARQUIVO`, no post inteiro, com todas as partes da thread num arquivo só. Cada gancho vai montado no post dele. Espere o comando terminar e relate todos os lados que ele mostrar (`spec`, `copy`, `funcao`, `volta`). A spec segue o [modelo](video/revisor/spec-modelo.md); sem ela, o lado `spec` não roda.
- O lado `volta` só avisa ([a medida](video/escrita-post.md#o-lado-volta-só-avisa)). Leia os motivos: se um deles for verdadeiro, refaça. Não junte história do projeto a uma opinião só para calar o aviso.
- Uma foto a 390 px mostra no máximo 2 linhas por bloco e imagem legível.

Quem julga o gancho é o dono: a pergunta `p-gancho` [saiu do check de post](video/escrita.md#o-revisor). Antes de entregar, compare o gancho com os que ele aprovou.

## 7. A imagem

A referência é o Adam Holter: o dado desenhado com clareza. Vale o jeito, sem copiar o @, a fonte paga ou os textos dele. O estudo, com um exemplo por ponto, fica só na VPS: `~/video-dados/persona/posts/referencias-imagem/estilo.md`.

- **O desenho é o assunto.** Desenhe a coisa contada (cédulas, relógios, telas) antes de pensar em barra.
- **Uma cor só no que importa**, o resto em cinza, sobre fundo branco e com muito vazio. Sem emoji, ícone de enfeite ou moldura.
- **Subtítulo cinza com a medida:** o que foi contado e em que escala.
- **Rodapé cinza com fonte, data e ressalva.** A ressalva é a mais forte contra o próprio dado.
- **Todo número é conferido na fonte** antes de entrar no desenho.

O molde desenha a partir de um JSON e só grava a imagem que passa:

```bash
python scripts/crew.py pesado -- ~/video-venv/bin/python -m scripts.imagem_post DADOS.json PASTA
```

Os tipos são `barras`, `numero`, `lista` e `cedulas`; os campos de cada um estão em `scripts/imagem_post/molde.py`. O check reprova:

- tamanho diferente de 1080x1350;
- título com mais de 2 linhas, ou texto que passa da área dele;
- falta do subtítulo, ou da fonte, data ou ressalva no rodapé;
- letra menor que 28 px (26 no rodapé);
- fundo que não é branco, falta da cor de destaque ou uma segunda cor.

O check vê se o campo está preenchido. Se a medida, a fonte e a ressalva são verdadeiras, e se o desenho é o assunto, quem confere é você, olhando a imagem a 390 px.

**Em aberto, até o dono escolher a imagem do voto cego:**

- qual das 4 versões vira o exemplo;
- se o título traz a conclusão, com a segunda linha na cor (A, B e C), ou só diz o que é (D). O molde aceita os dois.

### Retomadas no X

Na VPS, o temporizador `posts-guardados.timer` chama `posts-guardados.service`.
O serviço roda `guardados/voltar.py` na pasta privada dos posts, fora deste repositório.
Cada retorno deixa um arquivo `guardados/<id>.voltou` com o dia da devolução.
Para identificar a versão, consulte o número final em `guardados/<id>.json`. A data não basta.

O aplicativo só lê esses arquivos. A faixa Retomar exige um post para revisar
com o mesmo ID e número de versão da cópia. Outra versão, aprovação ou cópia
ilegível elimina essa indicação sem apagar o marcador. O botão Depois vale
só para a rodada aberta e não grava nessa pasta.

## 8. A fila pesada

Pedido e check de texto são espera de rede: rode direto, a fila dos dois papéis cuida da vez. `crew.py pesado` fica para imagem, vídeo e áudio.
