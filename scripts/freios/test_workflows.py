import os
import re
import subprocess
import textwrap
import unittest
from pathlib import Path

from scripts.freios.registro_da_pr import Pr, conferir
from scripts.freios.test_registro_da_pr import HEAD, REPO, revisao

RAIZ = Path(__file__).resolve().parents[2]
WORKFLOWS = RAIZ / ".github" / "workflows"
MODELO = RAIZ / ".github" / "PULL_REQUEST_TEMPLATE.md"
USES = re.compile(r"^\s*-?\s*uses:\s*(\S+)\s*$", re.M)


def ler(nome):
    return (WORKFLOWS / nome).read_text(encoding="utf-8")


class AsActionsEstaoFixadasPorSha(unittest.TestCase):
    def test_toda_action_de_todo_workflow_usa_sha_inteiro(self):
        arquivos = sorted(WORKFLOWS.glob("*.yml"))
        self.assertTrue(arquivos)
        for arquivo in arquivos:
            usadas = USES.findall(arquivo.read_text(encoding="utf-8"))
            for usada in usadas:
                if usada == "./.github/workflows/agent-etapa.yml":
                    self.assertIn(
                        arquivo.name,
                        (
                            "agent-explore.yml",
                            "agent-research.yml",
                            "agent-triage.yml",
                            "agent-prototype.yml",
                            "agent-benchmark.yml",
                        ),
                    )
                    continue
                with self.subTest(arquivo=arquivo.name, action=usada):
                    self.assertRegex(
                        usada,
                        r"^(?:[\w.-]+/[\w./-]+@[0-9a-f]{40}|\./\.github/workflows/(?:fabrica|agent-chaves)\.yml)$",
                    )

    def test_todo_checkout_busca_o_historico_e_nao_deixa_o_token_no_git(self):
        for arquivo in sorted(WORKFLOWS.glob("*.yml")):
            texto = arquivo.read_text(encoding="utf-8")
            with self.subTest(arquivo=arquivo.name):
                self.assertEqual(texto.count("persist-credentials: false"), texto.count("actions/checkout@"))
                self.assertEqual(texto.count("fetch-depth: 0"), texto.count("actions/checkout@"))
                self.assertNotIn("git fetch", texto)

    def test_workflows_nao_tem_comentario(self):
        for arquivo in sorted(WORKFLOWS.glob("*.yml")):
            with self.subTest(arquivo=arquivo.name):
                self.assertNotRegex(arquivo.read_text(encoding="utf-8"), r"(?m)^\s*#")


class WorkflowFreios(unittest.TestCase):
    def setUp(self):
        self.texto = ler("freios.yml")

    def test_nome_e_gatilhos(self):
        self.assertRegex(self.texto, r"(?m)^name: Freios$")
        self.assertRegex(self.texto, r"(?m)^  pull_request:$")
        self.assertRegex(self.texto, r"(?m)^  push:\n    branches: \[main\]$")

    def test_na_main_o_teste_em_execucao_termina_e_na_pr_o_push_novo_cancela(self):
        grupo = "freios-${{ github.event.pull_request.number || github.ref }}"
        cancela = "${{ github.event_name == 'pull_request' }}"
        self.assertIn(f"\nconcurrency:\n  group: {grupo}\n  cancel-in-progress: {cancela}\n\njobs:\n", self.texto)

    def test_roda_o_comando_unico_dos_freios_e_os_testes(self):
        self.assertIn("BASE_DO_LINT: origin/${{ github.event.repository.default_branch }}", self.texto)
        self.assertEqual(
            2, self.texto.count('python scripts/freios/freios.py --tudo --sem-testes --base "$BASE_DO_LINT" 2>&1 | tee')
        )
        self.assertIn(
            "PARTE: ${{ matrix.parte }}/5\n        run: python -m unittest scripts.freios.partes\n", self.texto
        )
        matriz = self.texto.split("\n  testes:\n")[1].split("\n  robo:\n")[0]
        self.assertIn("parte: [1, 2, 3, 4, 5]\n", matriz)
        self.assertIn("fail-fast: false", self.texto)

    def test_as_duas_matrizes_instalam_e_exigem_ffmpeg_com_cache(self):
        for arquivo, job in (("freios.yml", "testes"), ("suite-a-pedido.yml", "suite")):
            with self.subTest(arquivo=arquivo):
                trecho = ler(arquivo).split(f"\n  {job}:\n")[1].split("\n\n")[0]
                antes = trecho.split("python -m unittest scripts.freios.partes")[0]
                self.assertIn("python -m unittest scripts.freios.partes", trecho)
                self.assertIn("actions/cache@", antes)
                self.assertIn("path: ~/apt-ffmpeg/*.deb", antes)
                self.assertIn(
                    'Dir::Cache::archives="$HOME/apt-ffmpeg" install -y --no-install-recommends ffmpeg', antes
                )
                self.assertIn("ffmpeg -version", antes)
                self.assertIn("ffprobe -version", antes)
                self.assertIn('EXIGIR_FFMPEG: "1"', antes)

    def agregado(self):
        return self.texto[self.texto.index("  freios:\n") : self.texto.index("\n  regras:\n")]

    def dependencias_do_agregado(self):
        needs = re.search(r"(?m)^    needs: +\[([^\]]+)\] *$", self.agregado())
        self.assertIsNotNone(needs)
        return [nome.strip() for nome in needs[1].split(",")]

    def test_o_check_exigido_so_passa_com_as_regras_todas_as_partes_e_o_navegador(self):
        exigido = self.agregado()
        self.assertIn("    name: Freios\n    if: always()\n", exigido)
        self.assertCountEqual(self.dependencias_do_agregado(), ["regras", "selecao", "testes", "navegador", "robo"])
        self.assertIn("ROBO: ${{ needs.robo.result }}", exigido)
        self.assertIn("REGRAS: ${{ needs.regras.result }}", exigido)
        self.assertIn("TESTES: ${{ needs.testes.result }}", exigido)
        self.assertIn("NAVEGADOR: ${{ needs.navegador.result }}", exigido)

    def test_todo_job_e_exigido_pelo_check_menos_a_auditoria_que_e_check_proprio(self):
        jobs = set(re.findall(r"(?m)^  (\S[^:]*):", self.texto[self.texto.index("\njobs:\n") :]))
        exigidos = set(self.dependencias_do_agregado())
        self.assertEqual(jobs - exigidos, {"freios", "auditoria"})

    def exigir_imagem(self, job):
        dependencias = (RAIZ / "scripts/video/requirements.txt").read_text(encoding="utf-8")
        (versao,) = re.findall(r"^playwright==([\d.]+)$", dependencias, re.M)
        imagem = f"container: mcr.microsoft.com/playwright/python:v{versao}-noble"
        self.assertRegex(job, rf"(?m)^    {re.escape(imagem)}@sha256:[0-9a-f]{{64}}$")
        self.assertIn(f'test "$pacote" = "playwright=={versao}"', job)
        self.assertIn('python -m pip install --disable-pip-version-check "$pacote"', job)
        self.assertNotIn("playwright install", job)

    def test_robo_exige_chromium_e_ffmpeg_sem_pulos_fora_da_matriz_comum(self):
        matriz = self.texto.split("\n  testes:\n")[1].split("\n\n")[0]
        self.assertIn('ROBO_EM_JOB_PROPRIO: "1"', matriz)
        comando = "python -m scripts.freios.aberturas --robo python scripts/testes_sem_pulo.py scripts/robo_facebook"
        self.assertEqual(self.texto.count(comando), 1)
        job = self.texto.split("\n  robo:\n")[1].split("\n\n")[0]
        antes = job.removesuffix("run: " + comando)
        self.assertTrue(job.endswith("run: " + comando))
        self.exigir_imagem(antes)
        self.assertIn("apt-get update", antes)
        self.assertIn("timeout-minutes: 10", antes)
        self.assertIn("install -y --no-install-recommends ffmpeg", antes)
        self.assertIn("ffmpeg -version", antes)
        self.assertNotIn("continue-on-error", job)

    def test_o_navegador_roda_os_testes_do_x_e_reprova_se_algum_for_pulado(self):
        job = self.texto[self.texto.index("  navegador:\n") : self.texto.index("\n  auditoria:\n")]
        self.exigir_imagem(job)
        self.assertIn("VOTAR_CHROMIUM=", job)
        self.assertIn("timeout-minutes: 15", job)
        self.assertIn("PARTE: ${{ matrix.parte }}/5\n", job)
        self.assertIn("parte: [1, 2, 3, 4, 5]\n", job)
        comando = "python -m scripts.freios.aberturas python -m unittest -v scripts.freios.navegador"
        self.assertEqual(job.count("python -m unittest"), 1)
        self.assertIn(comando + ' 2>&1 | tee "$RUNNER_TEMP/posts_x.txt"\n          ! grep -E', job)
        self.assertNotIn("strace", job)
        self.assertIn("        shell: bash\n", job)
        self.assertIn('! grep -E "[.]{3} skipped|skipped=" "$RUNNER_TEMP/posts_x.txt"', job)
        self.assertNotIn("continue-on-error", self.texto)

    def job(self, nome):
        return re.split(r"(?m)^  (?=\S)", self.texto.split(f"\n  {nome}:\n")[1])[0]

    def test_a_decisao_e_um_job_so_antes_do_navegador_e_do_robo(self):
        selecao = self.job("selecao")
        self.assertIn(
            "BASE: ${{ github.event.pull_request.base.sha }}\n        run: python3 -m scripts.freios.navegador | tee -a",
            selecao,
        )
        self.assertNotIn("matrix", selecao)
        for nome in ("navegador", "robo"):
            with self.subTest(job=nome):
                self.assertIn(f"      {nome}: ${{{{ steps.cobertura.outputs.{nome} }}}}\n", selecao)
                job = self.job(nome)
                self.assertIn("    needs: selecao\n", job)
                self.assertEqual(
                    re.findall(r"(?m)^    if: (.+)$", job),
                    [
                        "${{ !cancelled() && (github.event_name == 'push' || github.event.pull_request.draft == false) "
                        f"&& needs.selecao.outputs.{nome} != 'nao' }}}}"
                    ],
                )
                self.assertNotIn("steps.cobertura", job)

    def check_obrigatorio(self, **mudancas):
        ambiente = dict.fromkeys(("REGRAS", "TESTES", "NAVEGADOR", "ROBO", "SELECAO"), "success")
        ambiente |= {"RODA_NAVEGADOR": "sim", "RODA_ROBO": "sim"} | mudancas
        script = textwrap.dedent(self.agregado().split("        run: |\n")[1])
        feito = subprocess.run(
            ["bash", "-e", "-c", script], env=os.environ | ambiente, capture_output=True, check=False
        )
        return feito.returncode == 0

    def test_job_pulado_pela_selecao_passa_no_check_obrigatorio(self):
        self.assertTrue(self.check_obrigatorio())
        for job in ("NAVEGADOR", "ROBO"):
            with self.subTest(job=job):
                self.assertTrue(self.check_obrigatorio(**{job: "skipped", f"RODA_{job}": "nao"}))

    def test_pulo_sem_a_selecao_mandar_ou_com_falha_reprova(self):
        for job in ("NAVEGADOR", "ROBO"):
            for mudancas in (
                {job: "skipped"},
                {job: "skipped", f"RODA_{job}": ""},
                {job: "skipped", f"RODA_{job}": "nao", "SELECAO": "failure"},
                {job: "failure", f"RODA_{job}": "nao"},
                {job: "cancelled", f"RODA_{job}": "nao"},
            ):
                with self.subTest(mudancas=mudancas):
                    self.assertFalse(self.check_obrigatorio(**mudancas))
        for job in ("REGRAS", "TESTES"):
            with self.subTest(job=job):
                self.assertFalse(self.check_obrigatorio(**{job: "skipped"}))

    def test_selecao_quebrada_com_tudo_rodado_passa(self):
        self.assertTrue(self.check_obrigatorio(SELECAO="failure", RODA_NAVEGADOR="", RODA_ROBO=""))

    def test_instala_ruff_e_as_dependencias_do_eslint_antes_dos_freios(self):
        antes = self.texto[: self.texto.index("- name: Freios\n")]
        self.assertIn("python -m pip install --disable-pip-version-check -r scripts/freios/requirements.txt", antes)
        self.assertIn("npm ci --ignore-scripts --no-audit --no-fund --prefix scripts/freios", antes)
        self.assertNotIn("if [ -f scripts/freios/package-lock.json ]", self.texto)

    def test_falha_se_alguma_ferramenta_for_pulada_e_olha_as_duas_saidas(self):
        self.assertIn('python -m scripts.freios.sem_pulo "$RUNNER_TEMP"/freios*.txt', self.texto)
        self.assertIn('tee "$RUNNER_TEMP/freios.txt"', self.texto)
        self.assertIn('tee "$RUNNER_TEMP/freios-da-pr.txt"', self.texto)
        self.assertEqual(self.texto.count("set -o pipefail"), 2)

    def test_a_pr_tambem_roda_os_freios_nos_arquivos_dela_com_as_dependencias_dela(self):
        trecho = self.texto[self.texto.index("Voltar aos freios da PR") : self.texto.index("Nenhuma ferramenta pulada")]
        self.assertIn("npm ci --ignore-scripts --no-audit --no-fund --prefix scripts/freios", trecho)
        self.assertIn("python scripts/freios/freios.py --tudo --sem-testes", trecho)
        self.assertEqual(trecho.count("env.FREIOS_DA_BASE == '1'"), 3)

    def test_a_pr_roda_os_freios_da_base_e_depois_volta_aos_da_pr(self):
        self.assertIn('git cat-file -e "origin/$BASE:scripts/freios/freios.py"', self.texto)
        self.assertIn('git archive "origin/$BASE" scripts/freios | tar -x', self.texto)
        self.assertIn("git checkout -- scripts/freios", self.texto)

    def test_a_ordem_e_base_depois_ferramentas_depois_freios_depois_testes(self):
        passos = [
            "Usar os freios da base",
            "Instalar ruff e ESLint\n",
            "- name: Freios\n",
            "Voltar aos freios da PR",
            "Instalar ruff e ESLint da PR",
            "Freios nos arquivos da PR",
            "Nenhuma ferramenta pulada",
            "- name: Testes",
        ]
        posicoes = []
        for passo in passos:
            posicoes.append(self.texto.index(passo, posicoes[-1] + 1 if posicoes else 0))
        self.assertEqual(posicoes, sorted(posicoes))

    def test_permissao_minima(self):
        self.assertRegex(self.texto, r"(?m)^permissions:\n  contents: read$")
        self.assertNotIn("write", self.texto)

    def test_job_da_auditoria_roda_a_auditoria_da_base_contra_a_base_da_mudanca(self):
        self.assertIn("name: Auditoria de dependências", self.texto)
        self.assertIn(
            'python -m scripts.freios.auditoria_npm --raiz "$GITHUB_WORKSPACE" --base "$BASE_SHA"', self.texto
        )
        self.assertIn('cd "$FREIOS_RAIZ"', self.texto)
        self.assertIn("github.event.pull_request.base.sha || github.event.before", self.texto)

    def test_o_checkout_traz_o_historico_inteiro(self):
        self.assertEqual(self.texto.count("fetch-depth: 0"), self.texto.count("actions/checkout@"))


class WorkflowRegistroDaPr(unittest.TestCase):
    def setUp(self):
        self.texto = ler("registro-da-pr.yml")

    def test_nome_do_job_e_gatilhos(self):
        self.assertRegex(self.texto, r"(?m)^name: Registro da PR$")
        self.assertIn("    name: Registro da PR\n", self.texto)
        self.assertRegex(self.texto, r"(?m)^  pull_request:$")
        self.assertRegex(self.texto, r"(?m)^  pull_request_review:$")

    def test_roda_o_check_da_base_com_o_head_do_evento(self):
        self.assertIn('git cat-file -e "origin/$BASE:scripts/freios/registro_da_pr.py"', self.texto)
        self.assertIn('cd "$FREIOS_RAIZ"\n          python -m scripts.freios.registro_da_pr', self.texto)
        self.assertNotIn("FREIOS_RAIZ=$GITHUB_WORKSPACE", self.texto)
        self.assertIn('git archive "origin/$BASE" scripts/freios', self.texto)
        self.assertIn("edited, labeled, unlabeled, ready_for_review", self.texto)
        self.assertIn("HEAD: ${{ github.event.pull_request.head.sha }}", self.texto)
        self.assertIn("PR: ${{ github.event.pull_request.number }}", self.texto)

    def test_so_le_a_pr_e_a_issue_vinculada(self):
        self.assertRegex(
            self.texto, r"(?m)^permissions:\n  actions: read\n  contents: read\n  issues: read\n  pull-requests: read$"
        )

    def test_nenhuma_rodada_e_cancelada_por_outra(self):
        self.assertNotIn("concurrency:", self.texto)
        self.assertNotIn("cancel-in-progress: true", self.texto)


class WorkflowReexecutarRegistro(unittest.TestCase):
    def setUp(self):
        self.texto = ler("reexecutar-registro-da-pr.yml")

    def test_roda_quando_um_comentario_de_pr_e_criado_ou_editado(self):
        self.assertRegex(self.texto, r"(?m)^  issue_comment:\n    types: \[created, edited\]$")
        self.assertIn("github.event.issue.pull_request", self.texto)

    def test_so_olha_comentario_de_quem_pode_registrar_e_que_traz_veredito(self):
        quem = 'contains(fromJSON(\'["OWNER","MEMBER","COLLABORATOR"]\'), github.event.comment.author_association)'
        self.assertIn(quem, self.texto)
        self.assertIn("contains(github.event.comment.body, 'Veredito:')", self.texto)

    def test_roda_so_o_codigo_da_base_e_nao_passa_o_comentario_ao_shell(self):
        self.assertNotIn("ref:", self.texto)
        self.assertNotIn("pull_request.head", self.texto)
        self.assertNotIn("github.event.comment.body }}", self.texto)
        self.assertNotIn("github.head_ref", self.texto)
        self.assertIn("PR: ${{ github.event.issue.number }}", self.texto)

    def test_so_ganha_o_poder_de_reexecutar_run(self):
        self.assertRegex(self.texto, r"(?m)^permissions:\n  actions: write\n  pull-requests: read$")
        self.assertNotIn("contents:", self.texto)

    def test_reexecuta_pelo_modulo_da_base(self):
        self.assertIn("python -m scripts.freios.reexecutar_registro", self.texto)
        self.assertIn("GITHUB_TOKEN: ${{ github.token }}", self.texto)

    def test_o_nome_nao_se_confunde_com_o_check_exigido(self):
        self.assertNotRegex(self.texto, r"(?m)^name: Registro da PR$")


FECHAMENTO_DO_MODELO = re.compile(r"^Closes https://github\.com/([\w.-]+/[\w.-]+)/issues/N$", re.M)


class ModeloDaPr(unittest.TestCase):
    def conferir(self, corpo):
        achado = FECHAMENTO_DO_MODELO.search(MODELO.read_text(encoding="utf-8"))
        repositorio = achado.group(1) if achado else REPO
        pr = Pr(
            corpo=corpo,
            head=HEAD,
            registros=[revisao(HEAD)],
            arquivos=["wiki/index.md"],
            autor="dono",
            repositorio=repositorio,
        )
        return conferir(pr)

    def test_o_modelo_cru_nao_passa_e_o_que_esta_em_comentario_nao_conta(self):
        ok, mensagem = self.conferir(MODELO.read_text(encoding="utf-8"))
        self.assertFalse(ok)
        self.assertIn("não tem a linha de atenção", mensagem)
        self.assertIn("não tem a URL completa da issue", mensagem)
        self.assertIn("não tem a linha de categoria", mensagem)

    def test_o_modelo_preenchido_passa(self):
        texto = MODELO.read_text(encoding="utf-8")
        texto = texto.replace("**Atenção:**", "**Atenção:** BAIXA", 1)
        texto = texto.replace("**Categoria:**", "**Categoria:** recurso", 1)
        texto = texto.replace("issues/N", "issues/3", 1)
        ok, mensagem = self.conferir(texto)
        self.assertTrue(ok, mensagem)

    def test_o_modelo_com_sem_issue_passa(self):
        texto = MODELO.read_text(encoding="utf-8")
        texto = texto.replace("**Atenção:**", "**Atenção:** MÉDIA", 1)
        texto = texto.replace("**Categoria:**", "**Categoria:** Pesquisa", 1)
        texto = FECHAMENTO_DO_MODELO.sub("Sem issue", texto, count=1)
        ok, mensagem = self.conferir(texto)
        self.assertTrue(ok, mensagem)

    def test_o_modelo_cita_os_dois_modulos_que_existem(self):
        texto = MODELO.read_text(encoding="utf-8")
        for modulo in ("registro_da_pr", "registrar_na_pr"):
            self.assertIn(modulo, texto)
            self.assertTrue((RAIZ / "scripts" / "freios" / f"{modulo}.py").is_file(), modulo)
        self.assertIn("python -m scripts.freios.registrar_na_pr", texto)


if __name__ == "__main__":
    unittest.main()
