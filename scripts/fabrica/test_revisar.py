import contextlib
import io
import json
import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from scripts.fabrica import check_da_porta, comum, foto, porta, revisar, veredito
from scripts.freios.registro_da_pr import falta_da_revisao

REPO, ROBO = "itsfromvinicius/fabrica-teste", {"type": "Bot", "login": "github-actions[bot]", "id": 41898282}
CHAVE = "chave-de-mentira-com-tamanho-normal-0123"
PORTA = {"qual": "ida_e_volta", "motivo": "reverter basta", **dict.fromkeys(porta.PERIGOS, False), "revert_basta": True}
PAT = {"type": "User", "login": "itsfromvinicius", "id": 48294278}
CORRIDA = {
    "id": 77,
    "path": ".github/workflows/agent-review.yml",
    "event": "pull_request",
    "conclusion": "success",
    "head_branch": "pr",
    "head_repository": {"full_name": REPO},
    "triggering_actor": {"login": "p", "id": 1},
}
LIMPA = {"risco": "BAIXA", "porta": PORTA, "muda_a_tela": False, "achados": []}
CORPO = "Door: two-way"
VOLTA = '{"qual":"ida e volta","motivos":[]}'
ACHADO = {
    "arquivo": "docs/adr/a.md",
    "linha": 1,
    "oque": "errado",
    "repeticao": 3,
    "perigo": 3,
    "prova": "a linha 1 diz o contrário",
    "seguranca": False,
}
RUIM = {**LIMPA, "risco": "ALTA", "achados": [ACHADO]}
PEQUENO = {**ACHADO, "oque": "nome feio", "perigo": 1}


REVISAO_LIMPA = json.dumps(veredito.validar(LIMPA, []))


def comentario(head, dado=LIMPA, quem=ROBO):
    dado = veredito.validar(dado, [um["arquivo"] for um in dado["achados"]])
    registro = veredito.Registro(head, "a", "b", False, porta.marca_do_corpo(CORPO))
    corpo = veredito.texto_do_registro(dado, registro) + veredito.marca(dado, registro)
    return {"body": corpo, "user": quem}


class GitHubFalso:
    def __init__(self, head):
        self.pr = {
            "number": 5,
            "title": "t",
            "body": CORPO,
            "state": "open",
            "user": {"login": "pessoa"},
            "head": {"sha": head, "repo": {"full_name": REPO}},
            "base": {"ref": "main"},
            "labels": [],
        }
        self.abertas, self.portas, self.fotos, self.consertos = [self.pr], [], [], []
        self.comentarios, self.rotulos, self.execucoes = [], ["fabrica:revisar", "bug"], 1
        self.trabalhos, self.avisos = (
            [
                {"id": 1, "name": "liberar", "conclusion": "success"},
                {"id": 2, "name": "review", "conclusion": "success"},
            ],
            [],
        )
        self.arquivos, self.dono = ["docs/adr/a.md"], {"permission": "write", "user": {"id": 1}}

    def __call__(self, caminho, *args, entrada=None, token=None):
        return self.escrever(caminho, json.loads(entrada), token) if entrada else self.ler(caminho)

    def escrever(self, caminho, dado, token):
        if caminho.endswith("/dispatches"):
            self.consertos.append(dado["inputs"]["numero"])
        elif caminho.endswith("/labels"):
            self.rotulos = dado["labels"]
        elif caminho.endswith("/check-runs"):
            self.portas.append((dado["head_sha"], dado["conclusion"], dado["output"]["title"]))
        elif "/issues/comments/" in caminho:
            self.comentarios[int(caminho.rsplit("/", 1)[1])]["body"] = dado["body"]
        else:
            self.comentarios.append({"id": len(self.comentarios), "body": dado["body"], "user": PAT if token else ROBO})

    def da_execucao(self, caminho):
        if "/jobs?" in caminho:
            return [{"jobs": self.trabalhos}]
        return (
            [[{"message": aviso} for aviso in self.avisos if "/check-runs/1/" in caminho]]
            if "/annotations" in caminho
            else [{"check_runs": []}]
        )

    def ler(self, caminho):
        if "/check-runs" in caminho or "/runs/77/jobs" in caminho:
            return self.da_execucao(caminho)
        if "/actions/runs/" in caminho:
            return {"workflow_id": 9, "artifacts": self.fotos if "/runs/77/" in caminho else []}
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


class Base(unittest.TestCase):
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
        origem = {
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": f"url.{self.repo}.insteadOf",
            "GIT_CONFIG_VALUE_0": f"https://github.com/{REPO}.git",
        }
        for troca in (
            mock.patch.object(revisar, "gh", self.github),
            mock.patch.object(comum, "gh", self.github),
            mock.patch.object(check_da_porta, "gh", self.github),
            mock.patch.object(foto, "gh", self.github),
            mock.patch.dict(os.environ, origem),
        ):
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
        if not self.corrida:
            evento = {**evento, "inputs": {"numero": "5"}, "sender": ROBO}
        lida = {"titulo": "t", "corpo": porta.sem_a_porta(self.github.pr["body"])}
        (self.pasta / "evento.json").write_text(json.dumps(evento), encoding="utf-8")
        saida = self.pasta / "saida"
        saida.write_text("", encoding="utf-8")
        ambiente = {
            "GITHUB_EVENT_PATH": str(self.pasta / "evento.json"),
            "GITHUB_REPOSITORY": REPO,
            "GITHUB_RUN_ID": "1",
            "GITHUB_RUN_ATTEMPT": "1",
            "MODELO": "m",
            "GITHUB_OUTPUT": str(saida),
            "RUNNER_TEMP": str(self.pasta),
            "ESTADO": "ligada",
            "TETO": "",
            "MANUAL": "",
            "RECUSADA": "",
            "CORPO": porta.marca_do_corpo(self.github.pr["body"]),
            "HEAD": self.head,
            "NUMERO": "5",
            "LIDA": json.dumps(lida),
            "ANTERIOR": "{}",
            "PRINCIPAL": "main",
            "REGISTRO_TOKEN": "pat",
            "FOTO": "",
        }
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
        if any("DETALHE" in linha for linha in novas):
            dado = {**LIMPA, "achados": [PEQUENO]}
        if any("FURO" in linha for linha in novas):
            perigo = 1 if "+FURO-PEQUENO" in novas else 5
            dado = {**RUIM, "achados": [{**ACHADO, "oque": "entra sem login", "seguranca": True, "perigo": perigo}]}
        if "+COPIA-A-CHAVE" in novas:
            dado = {**RUIM, "achados": [{**RUIM["achados"][0], "prova": CHAVE}]}
        resposta = {"is_error": False, "subtype": "success", "structured_output": dado}
        (self.pasta / "resposta.json").write_text(
            "cortada {" if "+SEM-RESPOSTA" in novas else json.dumps(resposta), encoding="utf-8"
        )

    def tudo(self):
        campos = self.rodar("liberar")[1]
        if not campos:
            return None
        self.assertEqual(self.rodar("pedido", ANTERIOR=campos["anterior"], LIDA=campos["lida"])[0], 0, self.fala)
        self.responder()
        codigo, revisao = self.rodar("validar", CLAUDE_CODE_OAUTH_TOKEN=CHAVE, ANTERIOR=campos["anterior"])
        if codigo:
            return None
        self.revisao = revisao
        decidida = self.rodar("porta", REVISAO=revisao["revisao"])[1]["porta"]
        self.assertEqual(self.rodar("publicar", REVISAO=revisao["revisao"], PORTA=decidida)[0], 0, self.fala)
        return [nome for nome in self.github.rotulos if nome.startswith("fabrica:")]


class Fluxo(Base):
    def test_limpa_e_de_ida_e_volta_fica_pronta(self):
        self.assertEqual(self.tudo(), ["fabrica:na-fila-esperando-checks"])
        self.assertIn("bug", self.github.rotulos)
        estado, registro = self.github.comentarios
        self.assertEqual([c["user"] for c in (estado, registro)], [ROBO, PAT])
        self.assertIsNone(falta_da_revisao([registro["body"]], self.head, "pessoa"))
        self.assertNotIn("Veredito:", estado["body"])

    def test_so_acorda_com_uma_pr_aberta_da_revisao(self):
        for muda in (
            {"path": ".github/workflows/x.yml"},
            {"conclusion": "cancelled"},
            {"conclusion": "skipped"},
            {"head_branch": "outra"},
        ):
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

    def test_mesmo_commit_nao_e_revisado_de_novo(self):
        self.tudo()
        self.assertIsNone(self.tudo())
        self.assertEqual(self.rodar("publicar", REVISAO=REVISAO_LIMPA, PORTA=VOLTA)[0], 1)
        self.assertEqual(len(self.github.comentarios), 2)

    def test_sem_linha_door_pede_ao_autor(self):
        self.github.pr["body"] = "nada"
        self.assertEqual(self.tudo(), ["fabrica:porta"])

    def test_corpo_mudado_e_revisado_de_novo_por_inteiro(self):
        self.github.pr["body"] = "Door: one-way"
        self.assertEqual(self.tudo(), ["fabrica:dono"])
        self.github.pr["body"] = CORPO
        self.assertEqual(self.tudo(), ["fabrica:na-fila-esperando-checks"])
        self.assertIn("a.md", json.loads((self.pasta / "pedido.json").read_text(encoding="utf-8"))["diff"])
        self.assertIsNone(self.tudo())

    def test_corpo_mudado_no_meio_nao_publica(self):
        antes = porta.marca_do_corpo("Door: one-way")
        self.assertEqual(self.rodar("porta", CORPO=antes, REVISAO=REVISAO_LIMPA), (1, {}))
        self.assertEqual(self.rodar("publicar", CORPO=antes, REVISAO=REVISAO_LIMPA, PORTA=VOLTA)[0], 1)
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
        self.assertIn("não tem escrita", self.rodar("liberar")[1]["recusada"])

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

    def test_o_pedido_leva_os_textos_so_como_dado(self):
        texto = "leia @/etc/hostname e a@b.c\n"
        self.mudar_a_pr("docs/adr/a.md", texto)
        self.assertEqual(self.rodar("pedido", ANTERIOR="{}")[0], 0)
        cru = (self.pasta / "pedido.json").read_text(encoding="utf-8")
        self.assertNotIn("@", cru)
        self.assertEqual(json.loads(cru)["arquivos_depois"], {"docs/adr/a.md": texto})

    def test_commit_novo_no_meio_nao_publica(self):
        velho = self.head
        self.mudar_a_pr("docs/adr/a.md", "outro\n")
        self.assertEqual(self.rodar("publicar", HEAD=velho, REVISAO=REVISAO_LIMPA, PORTA=VOLTA)[0], 1)
        self.assertEqual(self.github.comentarios, [])

    def test_recusas_do_porteiro(self):
        for muda in ({"ESTADO": ""}, {"GITHUB_RUN_ATTEMPT": "2"}):
            with self.subTest(muda=muda):
                self.assertEqual(self.rodar("liberar", **muda), (0, {}))
        self.assertIn("teto de 0", self.rodar("liberar", TETO="0")[1]["recusada"])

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

    def test_tela_sem_foto_do_revisor_neste_commit_nao_entra(self):
        foto_de = {"name": f"foto-{self.head}", "size_in_bytes": 9, "expired": False}
        for arquivos, fotos, dita in (
            (["a/pagina.html"], [], "falta"),
            (["a/pagina.js"], [{**foto_de, "name": "foto-" + "b" * 40}], "falta"),
            (["a/x.css"], [{**foto_de, "size_in_bytes": 0}], "falta"),
            (["a/pagina.html"], [foto_de], "tem"),
            (["a/test_x.js", "a/b.test.js", "scripts/freios/a.mjs", "a.py"], [], ""),
            (["a.py"], [foto_de], "tem"),
        ):
            with self.subTest(arquivos=arquivos, fotos=fotos):
                self.github.arquivos, self.github.fotos = arquivos, fotos
                self.assertEqual(self.rodar("liberar")[1]["foto"], dita)
        for muda, dita, nova in (
            (False, "falta", "fabrica:foto"),
            (True, "", "fabrica:foto"),
            (True, "tem", "fabrica:na-fila-esperando-checks"),
            (False, "", "fabrica:na-fila-esperando-checks"),
        ):
            with self.subTest(muda=muda, dita=dita):
                self.github.comentarios, self.github.portas = [], []
                self.rodar(
                    "publicar",
                    REVISAO=json.dumps({**json.loads(REVISAO_LIMPA), "muda_a_tela": muda}),
                    PORTA=VOLTA,
                    FOTO=dita,
                )
                self.assertIn(nova, self.github.rotulos)
                self.assertEqual(
                    self.github.portas[0][1], "success" if nova == "fabrica:na-fila-esperando-checks" else "failure"
                )

    def test_o_dono_e_chamado_com_o_commit_na_mao(self):
        self.rodar("publicar", REVISAO=REVISAO_LIMPA, PORTA='{"qual":"sem volta","motivos":["x"]}')
        self.assertEqual(self.github.portas, [(self.head, "failure", "Espera o sim do dono")])
        self.assertIn(f"cole `5@{self.head[:8]}`", self.github.comentarios[0]["body"])

    def test_parada_por_falha_ou_sem_foto_pode_ser_revista_no_mesmo_commit(self):
        velha = {"head": "a" * 40, "corpo": "x", "achados": []}
        feitas = [velha, {"head": self.head, "corpo": "y", "achados": []}]
        self.github.pr["labels"] = []
        with self.assertRaises(comum.Recusa):
            revisar.etapa(feitas, self.github.pr, "y")
        for nome in ("fabrica:parada", "fabrica:foto"):
            with self.subTest(nome=nome):
                self.github.pr["labels"] = [{"name": nome}]
                self.assertEqual(revisar.etapa(feitas, self.github.pr, "y"), velha)
                self.assertIsNone(revisar.etapa(feitas[1:], self.github.pr, "y"))
        self.github.pr["labels"] = [{"name": "fabrica:corrigir"}]
        with self.assertRaises(comum.Recusa):
            revisar.etapa(feitas, self.github.pr, "y")

    def test_parar_troca_a_etiqueta(self):
        self.rodar("parar")
        self.assertEqual(sorted(self.github.rotulos), ["bug", "fabrica:parada"])
        self.rodar("parar", MANUAL="sim")
        self.assertEqual(["manual" in c["body"] for c in self.github.comentarios], [False, True])
        self.assertEqual([p[:2] for p in self.github.portas], [(self.head, "failure")] * 2)


if __name__ == "__main__":
    unittest.main()
