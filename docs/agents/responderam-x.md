# Responderam a você: entrada privada do app

O app lê `robo-coleta/responderam.json`, irmão da pasta de posts. O leitor deve trocar o arquivo inteiro de forma atômica e com permissão 600, fora do Git. O servidor do app escuta só na interface local; não exponha o endpoint ou a pasta em um servidor público. Use o mesmo acesso privado do app.

Campos obrigatórios: `id` (comentário), `link` (URL no X), `autor` (sem `@`), `texto`, `publicado_em` (ISO com fuso), `acima` (objeto com `autor` e `texto` da fala do dono) e `respondido` (booleano). `reply` pode faltar; nesse caso o campo de edição começa vazio. O leitor não publica.

Para resposta direta, `acima` é o post imediatamente anterior. Para uma menção explícita ao dono no mesmo fio de uma fala anterior dele, envie `mencao_no_fio: true` e use essa fala em `acima`. O app distingue esses casos e põe as respostas diretas à frente. Sem vínculo ou sem fala confirmada, não envie ao app.

Uma resposta confirmada pelo leitor como já respondida também fica no arquivo, com `respondido: true`, para não reaparecer no grupo comum. Um registro inválido é ignorado e não tira da lista o rascunho comum de mesmo `id`. Não confunda abertura no X com resposta enviada. O botão “Não serve” usa o histórico privado de toques do app e sobrevive à releitura. As respostas pendentes não somem após 24 h; esse prazo continua valendo para o sininho comum.

Sem o arquivo, a lista anterior funciona como antes. A chegada dos dados é uma etapa à parte: o app não abre o X nem chama a API.
