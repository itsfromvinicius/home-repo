# Quanto do trabalho volta

`python -m scripts.fabrica retrabalho --desde 2026-12-27 --ate 2026-12-30` (PRs mescladas no período, limites inclusivos em UTC; a data sozinha é meia-noite). Só lê e não chama modelo: corpo e etiquetas pelo `gh`, linhas e origem pelo Git deste clone, que precisa ter o histórico inteiro e as mesclas do período (`git fetch`). Cada PR custa ao menos uma chamada à API.

- **Conserto:** a linha `Categoria: conserto` do corpo. O título não conta.
- **Entrada na principal:** cada mescla conta linhas uma vez, contra o primeiro pai de `origin/main` (ou `main` local se não houver essa referência remota). PRs incorporadas por outra aparecem como “mescla indireta”: contam para categoria e devoluções, sem repetir linhas nem atribuir frente. Se várias PRs apontam para a mesma entrada, vale a identificada na mensagem da mescla; sem identificação, nenhuma delas recebe o diff.
- **Código recente:** linha apagada ou alterada com menos de 7 dias na mescla, fora testes e lockfiles. Mudanças só de espaços, inclusive indentação e reformatação, contam como alterações tanto na contagem de linhas quanto na atribuição de idade e origem. A base de todas as PRs sai ao lado.
- **Origem:** provável quando 3 linhas ou mais, e pelo menos metade delas, vêm da mesma PR (sem os `.md`, se houver outra coisa). Em empate, a origem é incerta. Renomear sem editar não troca linhas. Sem linha elegível, não se presume que a PR só acrescentou. É quem mexeu por último, não prova de culpa.
- **Devolvida:** recebeu `agent:implement`. É piso: revisão fora da Fábrica não aparece, e a etiqueta pode ter sido posta à mão.
- **Frente:** aqui é a área dos caminhos com mais linhas alteradas, não a Frente do glossário.
- **Sem leitura:** o que o corpo, as etiquetas e o Git não separam (causa, ambiente, reversão, bug depois da mescla, modelo).
