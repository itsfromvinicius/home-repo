# Caminhos sensíveis do Repo de trabalho

Cada repo pode somar os próprios caminhos ao mínimo comum da Fábrica, em `.github/caminhos-sensiveis.json`:

```json
["conexao/", "firebase.json", "**/CLAUDE.md"]
```

- `pasta/` cobre tudo abaixo dela; um caminho sem `/` no fim é um arquivo só; `**/nome` é o arquivo em qualquer pasta. Não há outro curinga. A caixa das letras não conta.
- A lista só soma. O mínimo é `CAMINHOS_SENSIVEIS` (`scripts/freios/registro_da_pr.py`) e `PROTEGIDOS` (`scripts/fabrica/agente.py`).
- Vale a versão da base da PR, nunca a da proposta.
- Sem o arquivo, fica só o mínimo. Com o arquivo ilegível ou uma entrada fora do formato, tudo conta como sensível. Para consertar, abra uma PR com Atenção ALTA.

Onde a lista pesa:

- Check "Registro da PR" e registrador: a PR conta como ALTA. Como no mínimo comum, isso só barra a mescla nos casos graves de `scripts/freios/graves.py`; nos demais é aviso.
- Porta de mescla do Time (`scripts/crew_porta.py`) e conferência do agente por etiqueta (`.github/workflows/agente.yml`): o caminho é recusado como protegido.
