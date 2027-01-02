# Decisões no celular

O dono abre o link da página de Decisões para responder às perguntas que os agentes enviam com `ask --para dono`. Aqui, use apenas o comando de Decisões [da skill](../SKILL.md). [A jornada](../scripts/test_decisoes.py) cria duas perguntas fictícias no servidor real de teste e abre uma cópia em WebKit a 390 × 844.

## Percurso e prova

1. No print **01**, confira “Usar o fundo azul?”. Toque em **Não**, a opção não recomendada. A segunda pergunta aparece com o recibo **Salva** (02). O toque precisa acontecer depois dos 350 ms de proteção da troca de pergunta.
2. Em “Manter o título?”, toque em **Depois**, não em **Não sei**. O resumo (03) mostra uma resposta, “Recebido: Não”, e uma pergunta para depois. O registro precisa mostrar um envio para responder à primeira e um para pular a segunda. Leia também o estado gravado: a segunda continua aberta, com um adiamento e sem resposta, opção, entrega nem marca de “Não sei”. Só olhar o resumo não detecta um voto indevido gravado em silêncio.
3. Toque em **Ver as que deixei para depois (1)**. Confira a segunda pergunta (04) e recarregue. Ela reaparece como **1 de 1** (05); a primeira não volta. A releitura do arquivo precisa confirmar o mesmo estado e nenhum envio extra.
4. **Salva** não quer dizer entregue. O teste adianta só o relógio do servidor além dos 30 segundos para desfazer e roda duas rodadas. Em `resultado.txt`, confira uma única entrega ao agente de teste: o ID da primeira e “Não”. A segunda não pode gerar mensagem.

## Limites e manutenção

A [proteção comum](../scripts/test_prova.py) e [o bloqueio de rede](../scripts/loopback.c) valem também aqui. O teste usa uma porta própria, estado temporário e o receptor fictício de `DecisoesCase`. Não testa autenticação, um agente conectado, nem a leitura pelo chief. Após a limpeza, confira os cinco PNGs e o registro na pasta `Provas:`. Uma operação de rede negada reprova a execução mesmo se o navegador mostrar sucesso.

- Tela e recibos: scripts/decisoes/*, scripts/crew_recibo.py e docs/decisoes.md.
- Estado, servidor e entrega: scripts/crew_decisoes.py, scripts/crew_decisoes_servidor.py e scripts/crew_conversa.py.
- "Abrir versões": scripts/crew_prototipo.py; a prova em WebKit está em scripts/test_crew_prototipo.py (`NoCelular`).
- Ambiente de teste: scripts/test_crew_decisoes.py, scripts/test_crew_decisoes_navegador.py e scripts/test_crew.py.
