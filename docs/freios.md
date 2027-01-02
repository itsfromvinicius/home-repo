# Freios

`python scripts/freios/freios.py --commit` confere os arquivos do commit e quem o assina; `--tudo` confere o índice inteiro e os commits da branch. Cada verificação diz o conserto quando falha.

O teto de tamanho e de comentários de cada arquivo é a medida dele na `main` (calculada na hora, no ponto em que a branch saiu dela): encolher passa sem editar nada, crescer reprova e arquivo novo nasce dentro dos limites. Os tetos ficam em `scripts/freios/limites.json` e as exceções, com motivo, num só arquivo, `scripts/freios/excecoes.json` (que o ruff e o ESLint também leem); mudar um deles é decisão do dono.

Num clone novo, rode `npm ci --prefix scripts/freios` uma vez: ele instala o ESLint e o oxfmt e liga os ganchos (`.githooks`); sem isso, os freios e a mesa avisam.

Antes de conferir, o commit formata o que está no stage: `ruff format` em Python e `oxfmt` em JS/TS, largura 120. Arquivo com mudança fora do stage é formatado só no stage, e o disco fica como estava. Não formata (e diz) o que passaria de um teto de tamanho ou de função, nem durante merge, rebase, cherry-pick ou revert. No CI, só os arquivos da PR são conferidos, sem reescrever; PR que saiu da `main` antes do formatador só é avisada, até trazer a `main`.

Num worktree cujo `scripts/freios/node_modules` é um atalho, o oxfmt entra com `python3 -m scripts.freios.dependencias`: o `npm ci` falha ali, porque o atalho é só leitura.

Fronteiras: cada pasta com código é um módulo (os `crew*.py` soltos em `scripts/` formam um só; em `.pi/extensions`, o `fm-calm.ts` e suas peças em `lib/` formam outro), e o que é de dentro só pode ser importado de dentro, inclusive por teste. Quem é de fora usa as `entradas` de `scripts/freios/fronteiras.json`; módulo novo nasce fechado até ganhar uma. O import-linter confere Python e o dependency-cruiser confere JS/TS, no CI e no `--tudo`. No commit, por tempo, não rodam: só os imports dos arquivos do stage são lidos contra a mesma lista; ciclo, import dinâmico com caminho montado e violação criada por mudar só a lista ou o alvo aparecem só no CI. As violações que já existiam estão em `conhecidas`, uma por import: o CI usa a lista da `main`, então uma branch não se perdoa sozinha, e a linha de um import que sumiu tem de ser apagada. Os `prefixos` que juntam arquivos soltos num módulo também são os da `main`. `scripts/freios/fronteiras_a_caminho.json` tem os imports que as PRs abertas no dia da criação já traziam; não recebe linha nova, e some quando elas entrarem ou fecharem. Os outros arquivos soltos em `scripts/` ficam fora da regra de entrada e dentro da de ciclo.

O push não roda nada: cada verificação fica no commit ou no CI, com os testes; a suíte inteira fica no CI, não na VPS. O commit formata e confere só os arquivos dele, com o ESLint e o contrato dos fluxos: código que passa a exigir uma variável que o fluxo da `main` ainda não manda é recusado. Em merge, rebase, cherry-pick e revert o commit não formata; quem confere é o CI. Medido na VPS, o commit leva cerca de 1,2 s só com Python e cerca de 3 s com JS/TS, por causa do ESLint.

## Atualizar a prova de uma PR

Rode `python -m scripts.freios.registrar_na_pr prova --pr N --head SHA --cobertura total --nota arquivo.md` primeiro sem publicar. A nota não deve criar seções de nível 1 ou 2, repetir o título da prova nem incluir o rodapé. O comando acrescenta `<!-- fim-da-prova-real -->` em linha própria. Tudo abaixo desse limite fica intacto.

Se a prova antiga não tiver esse limite, o comando reconhece a marca de cobertura, o Head e até uma linha de nota antes do rodapé ou da próxima seção. Uma prova parcial antiga podia sair sem nota. Se houver prosa depois do Head, o editor exige o marcador. Quando houver dúvida, confira à mão e ponha o marcador entre a nota e o conteúdo que deve ficar. Repita o ensaio. Com `--publicar`, o comando relê o commit e o corpo antes de gravar. Se alguém editar nesse intervalo, refaça o ensaio. A releitura não bloqueia uma edição simultânea durante o envio.

## Duração das partes

Cada matriz de Freios tem três máquinas. A distribuição começa pelo módulo mais demorado e atribui cada módulo inteiro à máquina menos carregada. Dentro da máquina, `scripts.freios.nucleos` repete a divisão para um processo por núcleo (`nproc`). Cada processo tem `HOME` e `TMPDIR` privados. Os servidores de teste usam porta zero, que o sistema reserva ao abrir o socket. Os módulos em `SOZINHOS`, com os motivos em `partes.py`, rodam em série depois, no ambiente original. No X, `aberturas` envolve a árvore inteira e cada filho também confere o que abriu.

O job confere os ids iniciados contra a descoberta da parte, contando repetições. Para comparar também os pulos com a execução em série, use `PARTE=1/3 ROBO_EM_JOB_PROPRIO=1 EXIGIR_FFMPEG=1 python -m scripts.freios.nucleos "$(nproc)" --comparar` no Actions. Repita para 2/3 e 3/3. No ambiente do X, use `PARTE=1/3 python -m scripts.freios.aberturas python -m scripts.freios.nucleos "$(nproc)" --navegador --comparar`. A comparação imprime as diferenças e reprova se houver alguma. Sem `--comparar` cada teste só roda uma vez.

Cada rodada para em 600 s (`--prazo`), antes dos 15 minutos do job, e mostra no log até onde cada processo foi. Num teste travado, a última linha do processo parado diz qual é.

Os pesos da suíte comum ficam em `scripts/freios/tempos.json`, e o campo `medido_em` diz de onde vieram. Se, numa parte, os módulos de 0,5 s ou mais sem medida somarem mais de 10 s, o CI avisa e mostra o comando que regrava o arquivo. O comando só troca os pesos: atualize `medido_em` à mão com a rodada usada. Os pesos do navegador usam a mediana das rodadas 52679702444, 52680758006 e 52683014343 em que o módulo apareceu. No navegador, estimamos cada duração pelos horários das linhas do unittest detalhado, desde a linha anterior até a conclusão do teste. Para renovar `SEGUNDOS` em `scripts/freios/navegador.py`, use agora as linhas `tempo-de-modulo navegador <módulo> <segundos>`. Não misture com `tempo-de-modulo <módulo> <segundos>` da suíte comum: o mesmo módulo pode ter custos diferentes. Instalação e fila ficam fora desses pesos.

O robô que implementa não lê o log do CI. Quando o pedido cita `scripts.freios.partes` ou `tempos.json`, a Fábrica grava em `/tmp/ticket-tempos.txt` o número da última rodada verde de Freios na `main` e as linhas de tempo da suíte comum. Para regravar os pesos: `python -m scripts.freios.partes < /tmp/ticket-tempos.txt`. O shell do robô não grava em `scripts/`: ele extrai uma cópia com `mkdir /tmp/pesos && git archive HEAD scripts/freios | tar -x -C /tmp/pesos`, roda o comando dentro de `/tmp/pesos` e leva o `tempos.json` de lá para o repositório com Write. Se não houver rodada ou a leitura falhar, o pedido diz isso e segue (`scripts/fabrica/medidas_do_ticket.py`).

## Medir uma versão

`python -m scripts.fabrica.versoes_freios 52698935365` consulta o GitHub sem disparar nada. Passe IDs de execuções dos Freios. O relatório reúne as tentativas e outras execuções da mesma PR e SHA. Se Actions omitir a PR, só aceita uma associação única do commit. O push fica separado. Cancelamentos continuam visíveis mesmo quando outro SHA começou na mesma PR antes do cancelamento. Esse cruzamento não prova a causa.

O total vai da primeira criação à atualização final, inclusive intervalos entre tentativas. A espera máxima vai da criação do job ao início ou ao cancelamento sem máquina. Agregação soma os segundos executados pelo job Freios. O custo soma a duração dos jobs com máquina, inclusive falhas. Os resumos por desfecho mostram mediana, p90 por posto e máximo dos valores conhecidos. Dados incompletos não provam sucesso. Uma PR só atinge o alvo se todas as versões medidas forem verdes em até 120 s. De 121 a 300 s fica dentro do teto, acima disso o excede.

Para comparar, fixe as amostras antes de ler os tempos. Passe os IDs novos primeiro e acrescente `--antes ID ID ID --cargas carga.json`. O JSON associa o ID da primeira execução ao par de contagens de outros jobs em execução e em espera nesse instante, por exemplo `{"52698935365": [20, 1]}`. Use a mesma janela de observação nos dois lados. Sem carga, a comparação é inconclusiva.

Compare apenas versões verdes de PR com o mesmo uso do navegador. Para cada versão nova, aceite diferenças de até três executando, cinco esperando e cinco no total. Use a menor soma das duas diferenças, depois a menor diferença total e a criação mais antiga. O mesmo controle pode reaparecer. Compare as medianas pareadas com pelo menos três versões distintas de cada lado. O resultado descreve a amostra, não prova causalidade nem igualdade dos testes.

## Ambiente do navegador

O X e o robô usam a imagem oficial do Playwright para Python, com Chromium e WebKit prontos. Não há cache de pacotes desses jobs no repositório. Ao atualizar o Playwright, confira o digest da imagem da nova versão no registro da Microsoft e ajuste a imagem e a conferência de versão nos dois fluxos. O robô ainda instala o FFmpeg.

## Testes do X no navegador

Na PR eles só rodam se ela mudar algo que cobrem. No push na `main`, cada um só roda se o conteúdo que cobre ainda não passou: o job `verde` guarda no cache a marca desse conteúdo, e cache perdido faz rodar. Uma vez por dia roda tudo (`schedule`); teste que falha ou é pulado ali, ou que abre arquivo fora da lista, e job que estoura o prazo viram a parada `Teste quebrado na main`. Em `scripts/freios/` só conta o que está em `DOS_FREIOS`, e em `.github/` só `freios.yml` e `actions/`. O job `selecao` decide uma vez, antes de subir máquinas, para o navegador e para o robô do Facebook. A lista do que o navegador **não** cobre é `NAO_COBRE`, e a do que o robô cobre é `DO_ROBO`, ambas em `scripts/freios/navegador.py`. O robô também roda sob o monitor (`--robo`) e falha se abrir arquivo fora de `DO_ROBO`. O check `Freios` só aceita job pulado quando a seleção terminou bem e mandou pular; se a seleção falhar, os dois rodam. Quando um job não roda, o log da seleção explica o motivo.

O monitor (`scripts/freios/aberturas.py`) acompanha o unittest até o último descendente encerrar. Se qualquer programa abrir um caminho excluído, a parte falha. Para links simbólicos vale o destino. O inotify não identifica o leitor, portanto cada parte precisa de checkout exclusivo.

Pastas novas podem esconder leituras antes de ganhar uma vigília. Por isso, criar, mover ou apagar pastas na árvore invalida a captura. Os testes gravam fotos fora dela e não geram bytecode. Falta de eventos, fila cheia e perda de vigília também reprovam o job.
