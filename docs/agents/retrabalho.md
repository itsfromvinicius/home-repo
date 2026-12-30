# Quanto do trabalho volta

`python -m scripts.fabrica retrabalho --desde 2026-12-27 --ate 2026-12-30` (PRs mescladas no período, limites inclusivos em UTC; a data sozinha é meia-noite). Só lê e não chama modelo: corpo e etiquetas pelo `gh`, linhas e origem pelo Git deste clone, que precisa ter o histórico inteiro e as mesclas do período (`git fetch`). Cada PR custa ao menos uma chamada à API.

- **Conserto:** a linha `Categoria: conserto` do corpo. O título não conta.
- **Código recente:** linha apagada ou alterada com menos de 7 dias na mescla, fora testes e lockfiles. A base de todas as PRs sai ao lado.
- **Origem:** provável quando 3 linhas ou mais, e pelo menos metade delas, vêm da mesma PR (sem os `.md`, se houver outra coisa). É quem mexeu por último, não prova de culpa.
- **Devolvida:** recebeu `agent:implement`. É piso: revisão fora da Fábrica não aparece, e a etiqueta pode ter sido posta à mão.
- **Frente:** aqui é a área dos caminhos com mais linhas alteradas, não a Frente do glossário.
- **Sem leitura:** o que o corpo, as etiquetas e o Git não separam (causa, ambiente, reversão, bug depois da mescla, modelo).
