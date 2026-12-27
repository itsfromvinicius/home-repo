# Princípios do home-repo

## Meça o progresso pelo resultado em uso

A intenção do dono define o resultado. O método sugerido é uma hipótese, salvo exigência explícita. A prova mostra se chegamos lá. Uma interpretação nunca amplia autorização.

Antes de abrir mais trabalho, pergunte: **se pararmos aqui, o que alguém já consegue fazer melhor?** Se falta só colocar uma melhoria em uso, priorize essa última etapa. Pesquisa vale quando resolve uma dúvida que muda uma decisão, inclusive quando evita construir algo.

Exemplo: um teste confirma que o comparador detecta diferenças. Se a tela só diz «diferente», quem revisa ainda precisa procurar a versão anterior. A prova é conseguir localizar a alteração na própria tela.

Acompanhe o resultado pelo registro existente, da intenção à versão usada. Não conte mensagens, commits, PRs ou tokens como progresso. Diferencie implementado, disponível e usado. Observe também se o problema voltou, quanto custou resolver e se caiu a atenção total exigida do dono. Não preencha o tempo liberado com mais supervisão.

## Como trabalhar

1. O recurso mais escasso é a atenção do dono; depois o tempo; depois os tokens. Toda mudança diz quanto poupa da atenção dele. Toque trabalhos independentes em paralelo: se uma etapa travar, isole só o que depende dela e avance o resto sem pedir que o dono coordene.
2. Código determinístico sempre que der; modelo só onde há julgamento: o código junta, mede e confere, o modelo escolhe e escreve.
3. Leve e limpo (Bitter Lesson): não ensine ao modelo o que ele já faz bem nem prenda o passo a passo. Fica o objetivo, o contexto que só o dono tem, as ferramentas e os checks que provam o resultado. Regra velha, repetida ou sem uso sai.
4. A janela de contexto do chief e dos workers é protegida: todos na smart zone, compactando perto de 150 mil tokens.
5. Cada vez mais personalizado: o que o dono já decidiu não se pergunta de novo.
6. O repositório é público e só tem o core. O pessoal mora num repositório privado à parte (`scripts/pessoal.py`). No `config.json` dele: `nome` (como o dono assina recados) e `host` (endereço desta máquina na rede privada).
