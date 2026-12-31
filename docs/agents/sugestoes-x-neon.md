# Sugestões do X: escrita e revisão

O produtor versionado de rascunhos do sininho usa o Neon para reply, quote e ideia. O teto e a intercalação continuam antes de qualquer chamada. O escritor pode devolver zero opções. Sem fonte própria, não há chamada; sem cota no escritor ou no revisor, não há novo rascunho, ideia nem tentativa marcada, e a visita seguinte tenta de novo. Não existe fallback. Cartões existentes, respostas manuais, horários e envio ficam fora dessa etapa.

Falha que não é falta de cota tem limite. O escritor recebe uma única tentativa: resposta malformada, erro ou corte no meio marca os posts como tentados. O que o escritor entregou fica em `robo-coleta/lote-do-neon.json` até a revisão acabar. O revisor tem duas chamadas com falha; depois da segunda, o lote também é marcado e o arquivo some. A visita que encontra um lote guardado cuida só dele, sem refazer a escrita. Post vencido (24 horas) sai do lote.

A leitura, a fila e as duas fases dividem 17 minutos contados do início da visita ao sininho (`prazo_x.py`), menos que os 20 do serviço. Com menos de um minuto, nenhuma chamada começa. Acabar o tempo na fila não gasta tentativa.

O pedido ao escritor diz as regras que barram um texto. Ponto final não barra. Reply e quote saem em inglês; a ideia sai em português. Nomes como `Node.js` e `main.py` passam; domínio sem `https` e emoji não.

Um texto só entra se passar nas regras de código, apontar a URL exata de um post próprio completo do catálogo `meus-posts.jsonl` e receber três respostas positivas do revisor Neon para o texto exato: correção do texto, voz e contribuição específica apoiada naquela fonte. Afinidade de tema ou link válido por si só não basta. A ficha `contribuicao` guarda o motivo, o formato e a fonte; é compatível com a lista curta de Responder. Se nenhuma opção passar, não há cartão novo.

A voz vem do catálogo de posts próprios. Escritor e revisor recebem também casos inventados pela retro, que ensinam três focos: responder antes de perguntar, situar qualquer número e preferir uma escolha concreta a um conselho. Texto com duas perguntas merece atenção na edição, mas não é barrado por isso. Exemplo real e frase copiada ficam fora do Git. A qualidade do Neon é medida em comparação cega e privada, que não decide a adoção dele. Levar o código à `main` não instala nada, não atualiza a cópia congelada de onde a rotina atual roda e não ativa timer.
