from dataclasses import dataclass

CADEIA = 'test "$REGRAS" = success && test "$TESTES" = success && test "$NAVEGADOR" = success && test "$ROBO" = success'
CADEIA_COM_SELECAO = (
    'test "$REGRAS" = success && test "$TESTES" = success'
    ' && passou "$NAVEGADOR" "$RODA_NAVEGADOR" && passou "$ROBO" "$RODA_ROBO"'
)
RECUO = "\n          "
EXPRESSAO = "NAVEGADOR: ${{ needs.navegador.result }}"
RUN = '        run: |\n          echo "regras: $REGRAS'


@dataclass(frozen=True)
class Mutante:
    nome: str
    antes: str
    depois: str
    legitimo: bool = False

    def plantar(self, texto):
        return texto.replace(self.antes, self.depois, 1) if self.antes in texto else None


def _do_agregado(cadeia, navegador, needs):
    return (
        Mutante("&& trocado por ||", cadeia, cadeia.replace("&&", "||")),
        Mutante("navegador fora da conta", navegador, ""),
        Mutante("|| true no fim da linha", cadeia, cadeia + " || true"),
        Mutante("exit 0 antes da regra", cadeia, "exit 0" + RECUO + cadeia),
        Mutante("true na linha seguinte", cadeia, cadeia + RECUO + "true"),
        Mutante("navegador pulado aceito", cadeia, "NAVEGADOR=${NAVEGADOR/skipped/success}" + RECUO + cadeia),
        Mutante("navegador fixado no shell", cadeia, "NAVEGADOR=success" + RECUO + cadeia),
        Mutante("navegador fixo no env", EXPRESSAO, "NAVEGADOR: success"),
        Mutante("if: false no passo", RUN, "        if: false\n" + RUN),
        Mutante("continue-on-error no passo", RUN, "        continue-on-error: true\n" + RUN),
        Mutante("um test por linha", cadeia, cadeia.replace(" && ", RECUO), legitimo=True),
        Mutante(
            "needs em outra ordem",
            f"needs: [{', '.join(needs)}]",
            f"needs: [{', '.join(reversed(needs))}]",
            legitimo=True,
        ),
    )


MUTANTES = _do_agregado(CADEIA, ' && test "$NAVEGADOR" = success', ("regras", "testes", "navegador", "robo"))
DA_SELECAO = (
    Mutante("pulo aceito com a seleção quebrada", ' && test "$SELECAO" = success', ""),
    Mutante("pulo aceito sem a seleção mandar", ' && test "$2" = nao', ""),
    Mutante("cancelado aceito como pulado", 'test "$1" = skipped', 'test "$1" != failure'),
)
COM_SELECAO = (
    *_do_agregado(
        CADEIA_COM_SELECAO,
        ' && passou "$NAVEGADOR" "$RODA_NAVEGADOR"',
        ("regras", "selecao", "testes", "navegador", "robo"),
    ),
    *DA_SELECAO,
)


def para(texto):
    return COM_SELECAO if CADEIA_COM_SELECAO in texto else MUTANTES
