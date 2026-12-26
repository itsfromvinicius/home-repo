import contextlib
import io
import json
import os
import re
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from scripts.fabrica import check_da_porta, comum, porta, revisar, veredito
from scripts.freios.registro_da_pr import falta_da_revisao

FLUXOS = Path(__file__).parents[2] / ".github/workflows"
REPO, ROBO = "itsfromvinicius/fabrica-teste", {"type": "Bot", "login": "github-actions[bot]", "id": 41898282}
CHAVE = "chave-de-mentira-com-tamanho-normal-0123"
PORTA = {"qual": "ida_e_volta", "motivo": "reverter basta", **dict.fromkeys(porta.PERIGOS, False), "revert_basta": True}
PAT = {"type": "User", "login": "itsfromvinicius", "id": 48294278}
CORRIDA = {"path": ".github/workflows/agent-review.yml", "event": "pull_request", "conclusion": "success", "head_branch": "pr", "head_repository": {"full_name": REPO}, "triggering_actor": {"login": "p", "id": 1}}
LIMPA = {"veredito": "CLEAN", "risco": "BAIXA", "porta": PORTA, "achados": []}
CORPO = "Door: two-way"
VOLTA = '{"qual":"ida e volta","motivos":[]}'
RUIM = {**LIMPA, "veredito": "FINDINGS", "risco": "ALTA", "achados": [{"arquivo": "docs/adr/a.md", "linha": 1, "problema": "errado"}]}


def comentario(head, dado=LIMPA, quem=ROBO):
    registro = veredito.Registro(head, "a", "b", False, porta.marca_do_corpo(CORPO))
    corpo = veredito.texto_do_registro(dado, registro) + veredito.marca(dado, registro)
    return {"body": corpo, "user": quem}


class GitHubFalso:
    def __init__(self, head):
        self.pr = {"number": 5, "title": "t", "body": CORPO, "state": "open", "user": {"login": "pessoa"},
                   "head": {"sha": head, "repo": {"full_name": REPO}}, "base": {"ref": "main"}, "labels": []}
        self.abertas, self.portas = [self.pr], []
        self.comentarios, self.rotulos, self.execucoes = [], ["fabrica:revisar", "bug"], 1
        self.arquivos, self.dono = ["docs/adr/a.md"], {"permission": "write", "user": {"id": 1}}

    def __call__(self, caminho, *args, entrada=None, token=None):
        return self.escrever(caminho, json.loads(entrada), token) if entrada else self.ler(caminho)

    def escrever(self, caminho, dado, token):
        if caminho.endswith("/labels"):
            self.rotulos = dado["labels"]
        elif caminho.endswith("/check-runs"):
            self.portas.append((dado["head_sha"], dado["conclusion"], dado["output"]["title"]))
        else:
            self.comentarios.append({"body": dado["body"], "user": PAT if token else ROBO})

    def ler(self, caminho):
        if "/check-runs" in caminho:
            return [{"check_runs": []}]
        if "/actions/runs/" in caminho:
            return {"workflow_id": 9}
        if "/actions/workflows/" in caminho:
            return [{"workflow_runs": [{"conclusion": None}] * self.execucoes + [{"conclusion": "skipped"}] * 50}]
        if "/pulls?" in caminho:
            return self.abertas if caminho.endswith("head=itsfromvinicius%3Apr") else []
        if "/permission" in caminho:
            return self.dono
        if "/files" in caminho:
            return [[{"filename": nome} for nome in self.arquivos]]
        if "/comments" in caminho:
            return [self.comentarios]
        return [[{"name": nome} for nome in self.rotulos]] if "/labels" in caminho else self.pr


class Fluxo(unittest.TestCase):
    def setUp(self):
        pasta = TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        self.repo = self.pasta / "repo"
        self.repo.mkdir()
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.repo)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "t")
        self.git("config", "user.email", "t@t")
        self.escrever("LEIA.md", "x\n")
        self.git("switch", "-q", "-c", "pr")
        self.head = self.escrever("docs/adr/a.md", "texto\n")
        self.git("switch", "-q", "main")
        self.github, self.corrida = GitHubFalso(self.head), CORRIDA
        origem = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": f"url.{self.repo}.insteadOf", "GIT_CONFIG_VALUE_0": f"https://github.com/{REPO}.git"}
        for troca in (mock.patch.object(revisar, "gh", self.github), mock.patch.object(comum, "gh", self.github), mock.patch.object(check_da_porta, "gh", self.github), mock.patch.dict(os.environ, origem)):
            troca.start()
            self.addCleanup(troca.stop)

    def git(self, *args):
        return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.strip()

    def escrever(self, caminho, texto):
        Path(caminho).parent.mkdir(parents=True, exist_ok=True)
        Path(caminho).write_text(texto, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "x")
        return self.git("rev-parse", "HEAD")

    def mudar_a_pr(self, caminho, texto):
        self.git("switch", "-q", "pr")
        self.head = self.escrever(caminho, texto)
        self.git("switch", "-q", "main")
        self.github.pr["head"]["sha"] = self.head

    def rodar(self, passo, **mais):
        evento = {"repository": {"default_branch": "main"}, "workflow_run": self.corrida}
        lida = {"titulo": "t", "corpo": porta.sem_a_porta(self.github.pr["body"])}
        (self.pasta / "evento.json").write_text(json.dumps(evento), encoding="utf-8")
        saida = self.pasta / "saida"
        saida.write_text("", encoding="utf-8")
        ambiente = {"GITHUB_EVENT_PATH": str(self.pasta / "evento.json"), "GITHUB_REPOSITORY": REPO, "GITHUB_RUN_ID": "1", "GITHUB_RUN_ATTEMPT": "1", "MODELO": "m",
                    "GITHUB_OUTPUT": str(saida), "RUNNER_TEMP": str(self.pasta), "ESTADO": "ligada", "TETO": "", "MANUAL": "", "CORPO": porta.marca_do_corpo(self.github.pr["body"]), "HEAD": self.head, "NUMERO": "5",
                    "LIDA": json.dumps(lida), "PRINCIPAL": "main", "REGISTRO_TOKEN": "pat"}
        fala = io.StringIO()
        with mock.patch.dict(os.environ, {**ambiente, **mais}), contextlib.redirect_stdout(fala):
            codigo = revisar.main([passo])
        self.fala = fala.getvalue()
        return codigo, dict(linha.split("=", 1) for linha in saida.read_text(encoding="utf-8").splitlines())

    def responder(self):
        diff = json.loads((self.pasta / "pedido.json").read_text(encoding="utf-8"))["diff"]
        novas = [linha for linha in diff.split("\n") if linha.startswith("+")]
        dado = {**LIMPA, "porta": {**PORTA, "qual": "sem_volta" if "+APAGA-TUDO" in novas else "ida_e_volta"}}
        if any("ERRO-PLANTADO" in linha for linha in novas):
            dado = RUIM
        if "+COPIA-A-CHAVE" in novas:
            dado = {**RUIM, "achados": [{**RUIM["achados"][0], "problema": CHAVE}]}
        resposta = {"is_error": False, "subtype": "success", "structured_output": dado}
        (self.pasta / "resposta.json").write_text("cortada {" if "+SEM-RESPOSTA" in novas else json.dumps(resposta), encoding="utf-8")

    def tudo(self):
        campos = self.rodar("liberar")[1]
        if not campos:
            return None
        self.assertEqual(self.rodar("pedido", ANTERIOR=campos["anterior"], LIDA=campos["lida"])[0], 0, self.fala)
        self.responder()
        codigo, revisao = self.rodar("validar", CLAUDE_CODE_OAUTH_TOKEN=CHAVE)
        if codigo:
            return None
        decidida = self.rodar("porta", REVISAO=revisao["revisao"])[1]["porta"]
        self.assertEqual(self.rodar("publicar", REVISAO=revisao["revisao"], PORTA=decidida)[0], 0, self.fala)
        return [nome for nome in self.github.rotulos if nome.startswith("fabrica:")]

    def test_limpa_e_de_ida_e_volta_fica_pronta(self):
        self.assertEqual(self.tudo(), ["fabrica:pronta"])
        self.assertIn("bug", self.github.rotulos)
        estado, registro = self.github.comentarios
        self.assertEqual([c["user"] for c in (estado, registro)], [ROBO, PAT])
        self.assertIsNone(falta_da_revisao([registro["body"]], self.head, "pessoa"))
        self.assertNotIn("Veredito:", estado["body"])

    def test_so_acorda_com_uma_pr_aberta_da_revisao(self):
        for muda in ({"path": ".github/workflows/x.yml"}, {"conclusion": "failure"}, {"head_branch": "outra"}):
            self.corrida = {**CORRIDA, **muda}
            self.assertEqual(self.rodar("liberar"), (0, {}))
        self.corrida = CORRIDA
        self.github.abertas = [self.github.pr] * 2
        self.assertEqual(self.rodar("liberar"), (0, {}))

    def test_pr_bloqueada_espera_gente(self):
        self.github.pr["labels"] = [{"name": "agent:blocked"}]
        self.assertEqual(self.rodar("liberar"), (0, {}))

    def test_limpa_e_sem_volta_espera_o_dono(self):
        self.mudar_a_pr("scripts/pods/pods.py", "x = 1\n")
        self.assertEqual(self.tudo(), ["fabrica:dono"])
        self.assertIn("segredo e login", self.github.comentarios[0]["body"])

    def test_porta_que_o_revisor_nao_confirma_espera_o_dono(self):
        self.mudar_a_pr("docs/adr/a.md", "APAGA-TUDO\n")
        self.assertEqual(self.tudo(), ["fabrica:dono"])

    def test_achado_volta_ao_autor_e_a_conferencia_ve_so_a_diferenca(self):
        self.mudar_a_pr("docs/adr/a.md", "ERRO-PLANTADO\n")
        self.assertEqual(self.tudo(), ["fabrica:corrigir"])
        self.mudar_a_pr("docs/adr/b.md", "conserto\n")
        self.assertEqual(self.tudo(), ["fabrica:pronta"])
        visto = json.loads((self.pasta / "pedido.json").read_text(encoding="utf-8"))
        self.assertIn("conserto", visto["diff"])
        self.assertNotIn("a.md", visto["diff"])
        self.assertEqual(len(visto["achados_da_revisao_anterior"]), 1)

    def test_depois_de_duas_conferencias_com_achado_para(self):
        etiquetas = []
        for vez in range(3):
            self.mudar_a_pr("docs/adr/a.md", f"ERRO-PLANTADO {vez}\n")
            etiquetas.append(self.tudo())
        self.assertEqual(etiquetas, [["fabrica:corrigir"], ["fabrica:corrigir"], ["fabrica:parada"]])
        self.mudar_a_pr("docs/adr/a.md", "mais uma\n")
        self.assertIsNone(self.tudo())

    def test_mesmo_commit_nao_e_revisado_de_novo(self):
        self.tudo()
        self.assertIsNone(self.tudo())
        self.assertEqual(self.rodar("publicar", REVISAO=json.dumps(LIMPA), PORTA=VOLTA)[0], 1)
        self.assertEqual(len(self.github.comentarios), 2)

    def test_sem_linha_door_pede_ao_autor(self):
        self.github.pr["body"] = "nada"
        self.assertEqual(self.tudo(), ["fabrica:porta"])

    def test_corpo_mudado_e_revisado_de_novo_por_inteiro(self):
        self.github.pr["body"] = "Door: one-way"
        self.assertEqual(self.tudo(), ["fabrica:dono"])
        self.github.pr["body"] = CORPO
        self.assertEqual(self.tudo(), ["fabrica:pronta"])
        self.assertIn("a.md", json.loads((self.pasta / "pedido.json").read_text(encoding="utf-8"))["diff"])
        self.assertIsNone(self.tudo())

    def test_corpo_mudado_no_meio_nao_publica(self):
        antes = porta.marca_do_corpo("Door: one-way")
        self.assertEqual(self.rodar("porta", CORPO=antes, REVISAO=json.dumps(LIMPA)), (1, {}))
        self.assertEqual(self.rodar("publicar", CORPO=antes, REVISAO=json.dumps(LIMPA), PORTA=VOLTA)[0], 1)
        self.assertEqual(self.github.comentarios, [])

    def test_o_revisor_nao_recebe_a_linha_door(self):
        self.github.pr["body"] = "Muda x.\n\nDoor: two-way"
        self.rodar("pedido", ANTERIOR="{}")
        self.assertNotIn("two-way", (self.pasta / "pedido.json").read_text(encoding="utf-8"))

    def test_registro_de_outra_conta_nao_conta(self):
        self.github.comentarios = [comentario(self.head, quem={**ROBO, **muda}) for muda in ({"login": "x"}, {"id": 7})]
        self.assertTrue(self.rodar("liberar")[1])

    def test_quem_etiqueta_e_conferido_pelo_id(self):
        self.github.dono = {"permission": "write", "user": {"id": 2}}
        self.assertEqual(self.rodar("liberar"), (0, {}))

    def test_pr_na_fabrica_ou_no_github_e_manual(self):
        for nome in (".github/workflows/x.yml", "scripts/fabrica/porta.py", ".GitHub/x", ".sandcastle/x.ts"):
            self.github.arquivos = ["docs/adr/a.md", nome]
            self.assertEqual(self.rodar("liberar")[1]["manual"], "sim")
        self.github.arquivos = ["docs/fabrica.md"]
        self.assertEqual(self.rodar("liberar")[1]["manual"], "")

    def test_o_revisor_recebe_o_arquivo_inteiro_e_nao_segue_link(self):
        self.git("switch", "-q", "pr")
        Path("docs/adr/link.md").symlink_to("/etc/passwd")
        self.git("switch", "-q", "-c", "outra")
        self.git("branch", "-q", "-D", "pr")
        self.git("branch", "-q", "-m", "pr")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "x")
        self.git("switch", "-q", "main")
        self.mudar_a_pr("docs/adr/a.md", "texto\nmais\n")
        self.assertEqual(self.rodar("pedido", ANTERIOR="{}")[0], 0)
        visto = json.loads((self.pasta / "pedido.json").read_text(encoding="utf-8"))
        self.assertEqual(visto["arquivos_depois"], {"docs/adr/a.md": "texto\nmais\n"})

    def test_commit_novo_no_meio_nao_publica(self):
        velho = self.head
        self.mudar_a_pr("docs/adr/a.md", "outro\n")
        self.assertEqual(self.rodar("publicar", HEAD=velho, REVISAO=json.dumps(LIMPA), PORTA=VOLTA)[0], 1)
        self.assertEqual(self.github.comentarios, [])

    def test_recusas_do_porteiro(self):
        for muda in ({"ESTADO": ""}, {"GITHUB_RUN_ATTEMPT": "2"}, {"TETO": "0"}):
            with self.subTest(muda=muda):
                self.assertEqual(self.rodar("liberar", **muda), (0, {}))

    def test_historico_reescrito_nao_e_conferido(self):
        self.github.comentarios = [comentario(self.git("rev-parse", "main"), RUIM)]
        self.escrever("outro.md", "y\n")
        anterior = {"head": self.git("rev-parse", "main"), "achados": []}
        self.assertEqual(self.rodar("pedido", ANTERIOR=json.dumps(anterior))[0], 1)

    def test_diff_grande_demais_ou_vazio_nao_passa(self):
        self.mudar_a_pr("docs/adr/a.md", "x" * (revisar.MAXIMO_DO_DIFF + 1))
        self.assertEqual(self.rodar("pedido", ANTERIOR="{}")[0], 1)
        self.github.pr["head"]["sha"] = self.head = self.git("rev-parse", "main")
        self.assertEqual(self.rodar("pedido", ANTERIOR="{}")[0], 1)

    def test_resposta_cortada_ou_com_segredo_nao_vira_revisao(self):
        for texto in ("SEM-RESPOSTA\n", "COPIA-A-CHAVE\n"):
            self.mudar_a_pr("docs/adr/a.md", texto)
            self.assertIsNone(self.tudo())
        self.assertEqual(self.github.comentarios, [])

    def test_parar_troca_a_etiqueta(self):
        self.rodar("parar")
        self.assertEqual(sorted(self.github.rotulos), ["bug", "fabrica:parada"])
        self.rodar("parar", MANUAL="sim")
        self.assertEqual(["manual" in c["body"] for c in self.github.comentarios], [False, True])
        self.assertEqual([p[:2] for p in self.github.portas], [(self.head, "failure")] * 2)


def trabalhos_de(texto):
    partes = re.split(r"(?m)^  (\w+):\n(?=    name:)", texto.split("\njobs:\n")[1])
    return dict(zip(partes[1::2], partes[2::2], strict=True))


def passos_de(trabalho):
    return re.split(r"(?m)^      - ", trabalho.split("    steps:\n")[1])[1:]


class Trabalhos(unittest.TestCase):
    def setUp(self):
        self.texto = (FLUXOS / "revisar.yml").read_text(encoding="utf-8")
        self.trabalhos = trabalhos_de(self.texto)

    def permissoes(self, nome):
        achado = re.search(r"(?m)^    permissions:(?: \{\}\n|\n((?:      .+\n)+))", self.trabalhos[nome])
        return set((achado[1] or "").split("\n")) - {""}

    def test_leu_todos_os_trabalhos(self):
        self.assertEqual(list(self.trabalhos), ["liberar", "agente", "porta", "escrita", "esperar", "juntar", "parar"])

    def test_nenhum_checkout_e_da_pr(self):
        refs = re.findall(r"(?m)^          ref: (.+)$", self.texto)
        self.assertEqual(set(refs), {"${{ github.event.repository.default_branch }}"})
        self.assertEqual(len(refs), self.texto.count("actions/checkout@"))
        self.assertNotIn("pull_request_target", self.texto)

    def test_a_chave_do_claude_so_chega_a_quem_nao_tem_permissao(self):
        com_chave = {nome: set(re.findall(r"secrets\.(\w+)", texto)) for nome, texto in self.trabalhos.items() if "secrets." in texto}
        self.assertEqual(com_chave, {"agente": {"CLAUDE_CODE_OAUTH_TOKEN"}, "escrita": {"FACTORY_PAT"}})
        self.assertEqual(self.permissoes("agente"), set())
        self.assertNotIn("github.token", self.trabalhos["agente"])
        self.assertNotIn("artifact", self.texto)

    def test_quem_escreve(self):
        self.assertIn("\npermissions: {}\n", self.texto)
        escrevem = {nome for nome in self.trabalhos if any("write" in p for p in self.permissoes(nome))}
        self.assertEqual(escrevem, {"escrita", "esperar", "juntar", "parar"})
        self.assertEqual({nome for nome in self.trabalhos if "      contents: write" in self.permissoes(nome)}, {"juntar"})

    def test_o_agente_nao_tem_ferramenta_e_a_versao_e_fixa(self):
        self.assertIn('--tools "" --strict-mcp-config --setting-sources ""', self.trabalhos["agente"])
        self.assertRegex(self.trabalhos["agente"], r"claude-code@\d+\.\d+\.\d+")

    def test_nada_do_evento_entra_no_shell_e_toda_acao_e_presa(self):
        for texto in self.trabalhos.values():
            for passo in passos_de(texto):
                self.assertNotIn("${{", passo.partition("run:")[2])
            for acao in re.findall(r"uses: (.+)", texto):
                self.assertRegex(acao, r"\A[\w/-]+@[0-9a-f]{40}\Z")

    def test_o_merge_pede_etiqueta_pronta_e_chave_ligada(self):
        self.assertIn("if: ${{ needs.escrita.outputs.destino == 'fabrica:pronta' && vars.FABRICA_MERGE == 'ligada' }}", self.trabalhos["esperar"])
        self.assertIn("\n  group: fabrica-revisar-${{ github.event.workflow_run.conclusion == 'success' && github.event.workflow_run.head_branch || github.run_id }}\n  queue: max\n", self.texto)


if __name__ == "__main__":
    unittest.main()
