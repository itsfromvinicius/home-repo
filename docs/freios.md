# Freios

`python scripts/freios/freios.py --commit` confere os arquivos do commit e quem o assina; `--tudo` confere o índice inteiro e os commits da branch. Cada verificação diz o conserto quando falha.

O teto de tamanho e de comentários de cada arquivo é a medida dele na `main` (calculada na hora, no ponto em que a branch saiu dela): encolher passa sem editar nada, crescer reprova e arquivo novo nasce dentro dos limites. Os tetos ficam em `scripts/freios/limites.json` e as exceções, com motivo, num só arquivo, `scripts/freios/excecoes.json` (que o ruff e o ESLint também leem); mudar um deles é decisão do dono.

Num clone novo, rode `npm ci --prefix scripts/freios` uma vez: ele instala o ESLint e o oxfmt e liga os ganchos (`.githooks`); sem isso, os freios e a mesa avisam.

Antes de conferir, o commit formata o que está no stage: `ruff format` em Python e `oxfmt` em JS/TS, largura 120. Arquivo com mudança fora do stage é formatado só no stage, e o disco fica como estava. Não formata (e diz) o que passaria de um teto de tamanho ou de função, nem durante merge, rebase, cherry-pick ou revert. No CI, só os arquivos da PR são conferidos, sem reescrever; PR que saiu da `main` antes do formatador só é avisada, até trazer a `main`.

O push não roda nada: cada verificação fica no commit, em até 3 s, ou no CI, com os testes e o ESLint; a suíte inteira fica no CI, não na VPS.
