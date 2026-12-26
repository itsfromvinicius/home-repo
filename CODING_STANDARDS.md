# Coding Standards

Regras que o revisor cobra lendo o diff. O que `scripts/freios/` já barra (tamanho, comentários, segredo, lint) fica de fora: não repita. A fonte de cada regra está entre parênteses.

## Código

- Função dividida só para caber no teto é achado. A divisão segue as costuras: cada trecho que faz uma coisa só vira uma função com nome próprio, sem espremer linhas. (`scripts/freios/funcoes.py`)
- Nome novo de função, arquivo ou texto usa o termo do `GLOSSARY.md`, não um sinônimo. (skill `pr`)

## O que é do dono

Não conserte: deixe como comentário para ele decidir.

- Exceção nova em `scripts/freios/excecoes.json`, ou número mudado em `scripts/freios/limites.json`. (`AGENTS.md`)
- Skill novo que ele não pediu. (`AGENTS.md`)

## O que não entra neste repo

- Skill que serve a um repo só. Ele vive no repo dele. (`AGENTS.md`)
- Fato pessoal sobre o dono. Vai para a pasta pessoal, por `scripts/pessoal.py`. (`AGENTS.md`)
- Glossário, ADR, spec, ticket ou pesquisa de outro repo. Ficam aqui só quando tratam deste ou cruzam repos. (`AGENTS.md`)

## Corpo da PR

- `Evidence` mostra o antes e o depois do que foi rodado: o teste que falhava e passa, a saída do comando ou a foto da tela. "Testes passam" sozinho é achado. (skill `pr`)
- `Door: two-way` com ação destrutiva ou decisão difícil de desfazer no diff é achado: é `one-way`. (skill `pr`)
- `Blast Radius` diz o que pode quebrar em quem usa o que mudou, não só o arquivo mudado. (skill `pr`)
