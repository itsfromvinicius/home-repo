# Prova dos checks (piloto em sombra)

`python -m scripts.prova_dos_checks --ref <branch>` julga pelo comportamento o check agregado `Freios` de `.github/workflows/freios.yml`. O comando não roda no CI, não bloqueia e não dispensa teste; os testes usam um exemplo e o fluxo real do repositório.

| Saída | Veredito | O que significa |
|---|---|---|
| 0 | ACEITO | Nas combinações executadas, `regras` e `testes` só ficam verdes com `success`; `navegador` e `robo`, com `success` ou com `skipped` quando a `selecao` terminou bem e mandou pular. `if`, `needs`, `env` e `continue-on-error` conferem. |
| 1 | REGRESSÃO | Um motivo por linha. |
| 2 | INCONCLUSIVO | Formato desconhecido ou erro do verificador. Nunca conta como verde. |

`--comparar` planta os mutantes de `mutantes.py` numa cópia e mostra quais sobrevivem a `scripts/freios/test_workflows.py`, com o custo de cada um.

## Independência

O resultado esperado fica no controle. Para julgar uma branch, rode o código da `main` e passe a branch em `--ref`; rodar de dentro da branch julgada deixa ela controlar os dois lados.

## Limites

- Lê só o subconjunto de YAML que o agregado usa hoje: um passo, mapas em bloco. O resto é INCONCLUSIVO.
- O passo roda em `bash` restrito, sem `PATH`, com prazo. Não é isolamento contra código hostil: julgue só referências deste repo. `--comparar` executa os testes da referência sem restrição.
- Um passo que use variável que ele não define, além de `CI` e `GITHUB_ACTIONS`, ou que desvie a saída de erro, é INCONCLUSIVO.
- Não julga os gatilhos, os outros jobs (só o `continue-on-error` deles; passos e matriz ficam de fora), a `auditoria` nem a proteção da branch.

## Antes de agendar

O comando não tem agenda. Para criar uma, falta medir o gasto por rodada, evitar avisos repetidos e ter o aval do Dono.
