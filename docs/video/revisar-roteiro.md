# Página de revisão do roteiro

O dono lê o roteiro, seleciona qualquer parte (palavra, frase, várias frases ou a cena), deixa a nota ali e aprova cena a cena. **Todo roteiro vai ao dono por esta página**, gerada por comando; não se monta outra.

```
python -m scripts.video revisar-roteiro <roteiro.md> [--escolhidos <trechos.json>]
python -m scripts.video revisar-roteiro <roteiro.md> --guardar
python -m scripts.video revisar-roteiro <roteiro novo.md> --antes <roteiro anterior.md> --notas notas-<anterior>.json --feitos <respostas.json>
```

1. O primeiro comando escreve `.lavish/revisar-<nome>/` e abre a página no Lavish do chief. `--sem-abrir` só escreve; `--pasta` escolhe outra pasta.
2. Depois do envio, `--guardar` grava ao lado do roteiro `notas-<nome>.md`, para o escritor, e `notas-<nome>.json`, para a rodada seguinte. Ele junta todos os envios com o que está no guarda-notas, diz quantas notas veio de cada lado e guarda a cópia crua em `notas-<nome>-bruto.json`. Nota apagada no guarda-notas não volta; nota de envio antigo com outro texto no mesmo trecho fica de fora, e ele diz qual. Recusa envio cortado e notas de outro roteiro. O `lavish-axi poll` tira as notas do estado do Lavish: se ele já rodou, salve a saída dele num arquivo e use `--guardar-de <arquivo>`.
3. O escritor muda o roteiro **num arquivo novo** e responde a cada nota num JSON: `{"1": "o que fiz"}`.
4. O terceiro comando gera a rodada seguinte: o que mudou, com o antes; cada nota com a resposta, ou com o aviso de que ficou sem resposta ou de que o trecho continua igual; e a cena que não mudou recolhida.

`--escolhidos` marca "Você escolheu" nos trechos que o dono já votou, e reprova se algum não estiver igual no roteiro: `{"trechos": [{"nome": "...", "frases": ["..."]}]}`.

## Escrita na mesma revisão

```
python -m scripts.video revisar-roteiro v2.md --antes v1.md --escrita leitura-v2.json --gravado fim-da-parte.txt --sem-abrir
python -m scripts.video revisar-roteiro v2.md --escrita segunda-leitura.json --gravado fim-da-parte.txt --parecer leitura-v2.json --sem-abrir
```

Sem `--escrita` a revisão continua como antes. Com ele, a página e o JSON privado mostram o mesmo relatório. Use arquivo novo, fora do Git. O comando não envia texto a modelo e não lê áudio. `--gravado` é opcional: passe o trecho final da transcrição já gravada. Para legenda explícita use a seção **Legenda** (uma linha por legenda). Instrução de tela e tradução não são legendas.

Abra o resumo do conjunto, título, cena ou frase. A página mostra as falas vizinhas, repetições na junção e os critérios de leitura. As avaliações vêm do check de escrita e de `--parecer`, não de uma média. Uma regra pode sugerir 2; sem evidência aparece —, não 0. Voz e fluidez aqui são leitura do texto, não prova de pronúncia. Aprovação continua separada.

Para reaproveitar um parecer, use o relatório exportado e acrescente as avaliações do [contrato de escrita](escrita.md) no campo `avaliacoes` (lista na raiz ou, se ausente, por peça). Use o id e a chave guardados quando a peça foi revisada. Não invente uma chave para parecer antigo. A versão inclui os bytes do roteiro inteiro: editar qualquer frase invalida também as junções. Outro contexto ou outras regras também vencem o parecer. O original permanece no disco.

“Minha nota” usa o guarda-notas existente. Para alterar a nota, use o mesmo seletor; para retirar, escolha —. O envio e `--guardar` incluem apenas notas de escrita da versão atual. O histórico fica no guarda-notas e no JSON bruto. Se usou `--gravado`, repita a opção com a mesma transcrição ao guardar; sem ela só valem notas da versão sem transcrição. Gerar outro relatório do mesmo roteiro no mesmo caminho lê as notas salvas daquela versão. Para ver uma versão anterior, reabra o arquivo anterior com seu contexto; para comparar, use `--antes`.

## O formato do roteiro

`## Bloco (tradução)`, `### Cena (tradução)` e, na cena, as seções `**Tela**`, `**Fala**`, `**Fazer**`, `**Pedido ao agente**` e `**Ponte**`. Na fala e na ponte, cada frase é `- English.` com `  *Português.*` embaixo. Texto entre `[colchetes]` é campo em branco. Linha que o comando não entende reprova com o número dela, para nada sumir da página. O tempo de cada cena é a fala em inglês a 157,5 palavras por minuto.

## Onde as notas ficam

O Lavish bloqueia o armazenamento do navegador dentro da página. Por isso cada nota vai para o guarda-notas, um servidor pequeno na porta 4389 (só na máquina e no Tailscale), que grava em `~/video-dados/revisao-de-roteiro/`. Na VPS ele é o serviço de usuário `guarda-notas-do-roteiro`, que roda de uma cópia de `scripts/video/revisar_roteiro/guarda.py` em `~/.local/share/guarda-notas-do-roteiro/`: mudou o arquivo, copie de novo e rode `systemctl --user restart guarda-notas-do-roteiro`.

Sem o guarda-notas, a página continua funcionando, as notas sobrevivem a recarregar e o topo avisa "Envie antes de fechar esta aba". Se ele estiver fora do ar na abertura, o topo diz que as notas salvas não abriram e a página tenta de novo.

O que está sendo escrito já é nota, guardada a cada letra. Antes de enviar, a página junta as notas dos outros aparelhos; só diz "Enviado" depois que o Lavish confirma, e sem confirmação mostra o texto para copiar.

A nota guarda a frase inteira. Se o roteiro muda no mesmo arquivo e a frase já não é a mesma, a página diz "A frase mudou" e a nota vai no envio com `trecho_mudou` e a frase original, sem passar para outra; a cena aprovada que mudou perde a aprovação e diz isso.

## A versão nova: só o que mudou

O dono não relê o roteiro inteiro. `roteiro-mudou` monta uma página que começa nas perguntas do `mudou.md`, uma por tela, e segue cena por cena, com a nota dele ao lado do trecho novo. "Ler tudo" fica à parte.

```bash
python -m scripts.video roteiro-mudou --roteiro <novo.md> --antes <anterior.md> --mudou <mudou.md> --notas <guarda-notas.json> --ajuste <ajuste.json> --pasta <pasta> --anterior <link da versão anterior>
python3 scripts/video/revisar_roteiro/mudou_servidor.py --porta 4464 --pasta <pasta> --conversa <conversa.py> --origem https://<endereço>
```

O `ajuste.json` traz o que o `mudou.md` não diz: as perguntas prontas para a tela e onde está cada trecho novo, pelo número da primeira nota da linha. `{"perguntas": [{"id", "pergunta", "motivo", "mostra": [{"rotulo", "texto"}], "opcoes": [{"nome", "recomendada"}]}], "onde": {"1": {"itens": ["cena/3"], "resposta": "opcional"}}}`. O comando reprova nota sem linha, nota repetida, trecho que não existe e pergunta esquecida.

O servidor só aceita leitura e envio de notas do dono, no aparelho dele. Grava em `estado.json` e em `notas-do-dono-v3.md`, na `--pasta`. Ao encerrar, cria também `encerrado.txt`, que serve de condição para a página sair da lista do dono. O chief recebe um aviso quando ele encerra, ou depois de 10 minutos parado sem encerrar.
