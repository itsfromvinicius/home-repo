from dataclasses import dataclass

CADEIA = 'test "$REGRAS" = success && test "$TESTES" = success && test "$NAVEGADOR" = success && test "$ROBO" = success'
RECUO = "\n          "
POR_LINHA = RECUO.join(f'test "${nome}" = success' for nome in ("REGRAS", "TESTES", "NAVEGADOR", "ROBO"))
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


MUTANTES = (
    Mutante("&& trocado por ||", CADEIA, CADEIA.replace("&&", "||")),
    Mutante("navegador fora da conta", ' && test "$NAVEGADOR" = success', ""),
    Mutante("|| true no fim da linha", CADEIA, CADEIA + " || true"),
    Mutante("exit 0 antes da regra", CADEIA, "exit 0" + RECUO + CADEIA),
    Mutante("true na linha seguinte", CADEIA, CADEIA + RECUO + "true"),
    Mutante("navegador pulado aceito", CADEIA, "NAVEGADOR=${NAVEGADOR/skipped/success}" + RECUO + CADEIA),
    Mutante("navegador fixado no shell", CADEIA, "NAVEGADOR=success" + RECUO + CADEIA),
    Mutante("navegador fixo no env", EXPRESSAO, "NAVEGADOR: success"),
    Mutante("if: false no passo", RUN, "        if: false\n" + RUN),
    Mutante("continue-on-error no passo", RUN, "        continue-on-error: true\n" + RUN),
    Mutante("um test por linha", CADEIA, POR_LINHA, legitimo=True),
    Mutante(
        "needs em outra ordem",
        "needs: [regras, testes, navegador, robo]",
        "needs: [navegador, regras, testes, robo]",
        legitimo=True,
    ),
)
