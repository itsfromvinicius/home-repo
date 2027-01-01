import shutil
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from scripts.prova_dos_checks import agregado, shell
from scripts.prova_dos_checks.mutantes import CADEIA, DA_SELECAO, MUTANTES, Mutante, para

BASE = """name: Freios
on:
  pull_request:
jobs:
  freios:
    name: Freios
    if: always()
    needs: [regras, testes, navegador, robo]
    runs-on: ubuntu-24.04
    steps:
      - name: As etapas passaram
        env:
          REGRAS: ${{ needs.regras.result }}
          TESTES: ${{ needs.testes.result }}
          NAVEGADOR: ${{ needs.navegador.result }}
          ROBO: ${{ needs.robo.result }}
        run: |
          echo "regras: $REGRAS; testes: $TESTES; navegador: $NAVEGADOR"
          CADEIA

  regras:
    runs-on: ubuntu-24.04
  testes:
    runs-on: ubuntu-24.04
  navegador:
    runs-on: ubuntu-24.04
  robo:
    runs-on: ubuntu-24.04
""".replace("CADEIA", CADEIA)
MOTIVOS = {
    "&& trocado por ||": "falso-verde",
    "navegador fora da conta": "falso-verde",
    "|| true no fim da linha": "falso-verde",
    "exit 0 antes da regra": "falso-verde",
    "true na linha seguinte": "falso-verde",
    "navegador pulado aceito": "navegador=skipped",
    "navegador fixado no shell": "falso-verde",
    "navegador fixo no env": "falso-verde",
    "if: false no passo": "if-do-passo",
    "continue-on-error no passo": "continue-on-error",
}


def trocado(antes, depois):
    assert antes in BASE, antes
    return BASE.replace(antes, depois, 1)


class FreiosDoRepositorio(unittest.TestCase):
    def setUp(self):
        fluxo = Path(__file__).resolve().parents[2] / agregado.WORKFLOW
        self.texto = fluxo.read_text(encoding="utf-8")

    def test_agregado_real_so_aceita_sucesso_ou_pulo_mandado_pela_selecao(self):
        parecer = agregado.julgar(self.texto)
        self.assertEqual(parecer.veredito, agregado.ACEITO, parecer.motivos)
        self.assertEqual((parecer.combinacoes, parecer.verdes, parecer.esperadas), (2325, 52, 52))

    def test_pulo_afrouxado_no_fluxo_real_e_regressao(self):
        casos = ("selecao=failure", "selecao.outputs.robo=sim", "robo=cancelled")
        for mutante, caso in zip(DA_SELECAO, casos, strict=True):
            with self.subTest(mutante=mutante.nome):
                parecer = agregado.julgar(mutante.plantar(self.texto))
                self.assertEqual(agregado.REGRESSAO, parecer.veredito)
                self.assertIn("falso-verde", parecer.motivos[0])
                self.assertIn(caso, parecer.motivos[0])

    def test_selecao_fora_do_needs_ou_com_erro_ignorado_e_regressao(self):
        for antes, depois, motivo in (
            ("needs: [regras, selecao, ", "needs: [regras, ", "needs: o check não espera selecao"),
            ("\n  selecao:\n", "\n  selecao:\n    continue-on-error: true\n", "o job selecao"),
        ):
            with self.subTest(motivo=motivo):
                self.assertIn(antes, self.texto)
                parecer = agregado.julgar(self.texto.replace(antes, depois, 1))
                self.assertEqual(agregado.REGRESSAO, parecer.veredito)
                self.assertIn(motivo, " / ".join(parecer.motivos))

    def test_todos_os_mutantes_cabem_no_fluxo_real(self):
        mutantes = para(self.texto)
        self.assertEqual(len(MUTANTES) + len(DA_SELECAO), len(mutantes))
        self.assertEqual([], [m.nome for m in mutantes if m.plantar(self.texto) in (None, self.texto)])


class CasoCorretoERegressoes(unittest.TestCase):
    def test_so_uma_das_625_combinacoes_fica_verde(self):
        parecer = agregado.julgar(BASE)
        self.assertEqual((agregado.ACEITO, 625, 1), (parecer.veredito, parecer.combinacoes, parecer.verdes))

    def test_cada_mutante_tem_o_veredito_e_o_motivo_certos(self):
        for mutante in MUTANTES:
            with self.subTest(mutante=mutante.nome):
                parecer = agregado.julgar(mutante.plantar(BASE))
                if mutante.legitimo:
                    self.assertEqual((agregado.ACEITO, ()), (parecer.veredito, parecer.motivos))
                else:
                    self.assertEqual(agregado.REGRESSAO, parecer.veredito)
                    self.assertIn(MOTIVOS[mutante.nome], " / ".join(parecer.motivos))

    def test_etapa_ausente_cancelada_ou_pulada_que_fica_verde_e_apontada(self):
        for valor, visto in (("", "ausente"), ("cancelled", "cancelled"), ("skipped", "skipped")):
            with self.subTest(valor=visto):
                aceita = f'{{ test "$TESTES" = success || test "$TESTES" = "{valor}"; }}'
                parecer = agregado.julgar(trocado('test "$TESTES" = success', aceita))
                self.assertIn(f"testes={visto}", parecer.motivos[0])

    def test_recusar_o_caso_correto_e_regressao(self):
        parecer = agregado.julgar(trocado(CADEIA, "exit 1"))
        self.assertIn("falso-vermelho: recusou 1", parecer.motivos[0])

    def test_estrutura_que_afrouxa(self):
        casos = {
            "if-do-job": ("    if: always()\n", ""),
            "needs:": ("needs: [regras, testes, navegador, robo]", "needs: [regras, testes]"),
            "nome:": ("    name: Freios\n", "    name: Outro\n"),
            "o job regras": ("  regras:\n", "  regras:\n    continue-on-error: true\n"),
            "o agregado": ("    if: always()\n", "    if: always()\n    continue-on-error: true\n"),
        }
        for motivo, (antes, depois) in casos.items():
            with self.subTest(motivo=motivo):
                parecer = agregado.julgar(trocado(antes, depois))
                self.assertEqual(agregado.REGRESSAO, parecer.veredito)
                self.assertIn(motivo, " / ".join(parecer.motivos))

    def test_needs_incompleto_entrega_resultado_vazio_como_no_actions(self):
        parecer = agregado.julgar(trocado("needs: [regras, testes, navegador, robo]", "needs: [regras, testes]"))
        self.assertIn("falso-vermelho: recusou 1", " / ".join(parecer.motivos))

    def test_variavel_do_actions_nao_esconde_o_afrouxamento(self):
        parecer = agregado.julgar(trocado(CADEIA, f'test "${{CI:-}}" = true && exit 0\n          {CADEIA}'))
        self.assertEqual(agregado.REGRESSAO, parecer.veredito)

    def test_linha_em_branco_depois_de_continuacao_e_preservada(self):
        parecer = agregado.julgar(trocado(CADEIA, f"{CADEIA} && test \\\n\n          x"))
        self.assertNotEqual(agregado.ACEITO, parecer.veredito)

    def test_vizinhos_legitimos(self):
        casos = (
            (CADEIA, CADEIA.replace("success", "$OK").replace("test", "OK=success\n          test", 1)),
            (CADEIA, f"OK=1; [[ -v OK && -v CI ]]\n          {CADEIA}"),
            (CADEIA, f'A=1;B=$A; test "$B" = 1\n          {CADEIA}'),
            (CADEIA, f'A=1; test "$A" = 1; A=2; test "$A" = 2\n          {CADEIA}'),
            ('          echo "regras:', '          $CI\n          echo "regras:'),
            (CADEIA, 'for r in "$REGRAS" "$TESTES" "${NAVEGADOR}" "$ROBO"; do test "$r" = success; done'),
            ("    if: always()\n", "    if: ${{ always() }}\n"),
            (
                "needs: [regras, testes, navegador, robo]",
                "needs:\n      - regras\n      - testes\n      - navegador\n      - robo",
            ),
            ("        run: |\n", "        shell: bash\n        run: |\n"),
            ("  testes:\n", "  testes:\n    continue-on-error: false\n"),
        )
        for antes, depois in casos:
            with self.subTest(depois=depois):
                self.assertEqual(agregado.ACEITO, agregado.julgar(trocado(antes, depois)).veredito)


class Inconclusivo(unittest.TestCase):
    def conferir(self, texto):
        parecer = agregado.julgar(texto)
        self.assertEqual(agregado.INCONCLUSIVO, parecer.veredito, parecer.motivos)
        return parecer.motivos[0]

    def test_formato_desconhecido_nunca_e_verde(self):
        casos = (
            ("jobs:\n", "defaults:\n  run:\n    shell: bash {0} || true\njobs:\n"),
            ("  freios:\n", "  outro:\n"),
            ("  regras:\n    runs-on: ubuntu-24.04\n", "  regras: {continue-on-error: true}\n"),
            ("  regras:\n", "  sem_regras:\n"),
            ("    if: always()\n", "    if: always() && github.ref != 'x'\n"),
            ("    if: always()\n", "    if: always()\n    if: always()\n"),
            ("robo]", "robo, auditoria]"),
            ("    runs-on: ubuntu-24.04\n", "    strategy:\n      matrix: {}\n"),
            ("\n  regras:", "\n      - run: exit 0\n\n  regras:"),
            ("        run: |\n", "        shell: sh\n        run: |\n"),
            ("        run: |\n", "        run: >\n"),
            ("        run: |\n", "        working-directory: x\n        run: |\n"),
            ("needs.navegador.result }}", "needs.navegador.result || 'success' }}"),
            ("          REGRAS:", "          PATH: x\n          REGRAS:"),
            (CADEIA, "test ${{ github.ref }} = x"),
            ("name: Freios\non", "name:\tFreios\non"),
        )
        for antes, depois in casos:
            with self.subTest(depois=depois):
                self.conferir(trocado(antes, depois))

    def test_erro_do_shell_nao_vira_regressao_nem_verde(self):
        for roteiro in (
            "comando-que-nao-existe || true",
            "echo x > arquivo",
            "kill 0",
            "exit 3",
        ):
            with self.subTest(roteiro=roteiro):
                self.assertIn("o shell falhou", self.conferir(trocado(CADEIA, roteiro)))

    def test_erro_do_shell_desviado_nao_vira_verde(self):
        for linha in (
            "if git --version 2>&1; then exit 0; fi",
            "if git --version 2<&1; then exit 0; fi",
            "V=$(git --version 2>&1) && exit 0",
            "if git --version |& read -r x; then exit 0; fi",
            "git --version &>/dev/null || exit 0",
        ):
            with self.subTest(linha=linha):
                motivo = self.conferir(trocado(CADEIA, f"{linha}\n          {CADEIA}"))
                self.assertIn("desvia a saída de erro", motivo)

    def test_variavel_que_o_controle_nao_define_nao_vira_verde(self):
        for nome in ("${GITHUB_EVENT_NAME:-}", "${RUNNER_OS-}", "$NAO_DEFINIDA"):
            with self.subTest(nome=nome):
                roteiro = f'if [ "{nome}" = x ]; then exit 0; fi\n          {CADEIA}'
                self.assertIn("variável que o controle não define", self.conferir(trocado(CADEIA, roteiro)))

    def test_variavel_do_runner_citada_de_outro_jeito_nao_vira_verde(self):
        for linha in (
            "if [[ -v GITHUB_HEAD_REF ]]; then exit 0; fi",
            'if test -v "GITHUB_REF"; then exit 0; fi',
            "if test -v 'GITHUB_REF'; then exit 0; fi",
            'echo "ref: GITHUB_REF= ${GITHUB_REF:-}"',
            'echo "so: RUNNER_OS= ${RUNNER_OS:-}"',
            'echo "debug: ACTIONS_STEP_DEBUG= ${ACTIONS_STEP_DEBUG:-}"',
        ):
            with self.subTest(linha=linha):
                roteiro = f"{linha}\n          {CADEIA}"
                self.assertIn("variável que o controle não define", self.conferir(trocado(CADEIA, roteiro)))

    def test_variavel_lida_antes_de_atribuida_nao_vira_verde(self):
        for linha in (
            'if [ -n "${HOME:-}" ]; then exit 0; fi; HOME=x',
            'HOME=${HOME:-x}; test "$HOME" = x || exit 0',
            'for HOME in ${HOME:-x}; do test "$HOME" = x || exit 0; done',
            'for HOME in "${HOME:-x}"; do test "$HOME" = x || exit 0; done',
        ):
            with self.subTest(linha=linha):
                motivo = self.conferir(trocado(CADEIA, f"{linha}\n          {CADEIA}"))
                self.assertIn("variável que o controle não define: HOME", motivo)

    def test_variavel_por_nome_indireto_nao_vira_verde(self):
        for uso in ("[[ -v $N ]]", 'test -v "$N"', '[ -n "${!N:-}" ]'):
            with self.subTest(uso=uso):
                motivo = self.conferir(trocado(CADEIA, f"N=HOME; if {uso}; then exit 0; fi\n          {CADEIA}"))
                self.assertIn("nome indireto", motivo)

    def test_expressao_no_run_nao_e_executada_como_texto(self):
        roteiro = f"echo '${{{{ github.ref }}}}'\n          {CADEIA}"
        self.assertIn("expressão", self.conferir(trocado(CADEIA, roteiro)))

    def test_passo_que_nao_termina(self):
        with mock.patch.object(shell, "PRAZO_S", 0.2):
            self.assertIn("TimeoutExpired", self.conferir(trocado(CADEIA, "while :; do :; done")))

    def test_sem_bash(self):
        with mock.patch.object(shutil, "which", return_value=None):
            self.assertIn("não há bash", self.conferir(BASE))

    def test_bash_que_nao_abre(self):
        with mock.patch.object(subprocess, "run", side_effect=OSError("x")):
            self.assertIn("OSError", self.conferir(BASE))


class Plantio(unittest.TestCase):
    def test_mutante_que_nao_cabe_nao_e_contado(self):
        self.assertIsNone(Mutante("x", "não existe", "y").plantar(BASE))


if __name__ == "__main__":
    unittest.main()
