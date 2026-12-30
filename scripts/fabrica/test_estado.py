import os
import subprocess
import textwrap
import unittest
from unittest.mock import patch

from scripts.fabrica import atualiza_pr as pr
from scripts.fabrica import estado, passo
from scripts.fabrica.test_desbloqueio import Plataforma
from scripts.fabrica.test_passo import HEAD
from scripts.fabrica.apoio_atualiza_pr import AUTOMATICO, AtualizaLocal
from scripts.fabrica.test_fluxos_dos_agentes import RAIZ, jobs

BLOQUEIO = "agent:blocked"
ATIVA = "agent:in-progress"
REVISAO = "agent:review"
PESSOA = "needs-a-human"


class Conflito(AtualizaLocal):
    def setUp(self):
        super().setUp()
        self.head, self.base, self.novo = self.preparar_resolucao()
        self.item = self.cliente.prs[1]
        self.item.update(clean=self.head, estado="DIRTY", labels=[{"name": BLOQUEIO}])
        self.escritas = []
        self.gh.side_effect = self.editar

    def editar(self, *args):
        if args[:2] == ("label", "create"):
            return ""
        if args[:2] == ("pr", "view"):
            return "\n".join(sorted(pr.etiquetas(self.item)))
        self.assertEqual(args[:3], ("pr", "edit", "1"))
        marcas = pr.etiquetas(self.item)
        for acao, nome in zip(args[3::2], args[4::2], strict=True):
            if acao == "--add-label":
                marcas.add(nome)
            else:
                self.assertEqual(acao, "--remove-label")
                marcas.remove(nome)
            self.assertLessEqual(len(marcas & estado.ESTADOS), 2)
            self.escritas.append(marcas.copy())
            self.item["labels"] = [{"name": t} for t in marcas]
        return ""

    def iniciar(self):
        plano = pr.selecionar(self.cliente, 1, AUTOMATICO)
        self.assertEqual(plano["conflito"], "true")
        passo = jobs("update-branch")[1]["liberar"].split("      - name: Transition labels")[1]
        script = textwrap.dedent(passo.split("        run: |\n")[1].split("      - name:")[0])
        saida = subprocess.run(
            ["bash", "-ec", 'gh() { echo "$*"; }\npython3() { echo "$*"; }\n' + script],
            env=dict(PR_NUMBER="1", HEAD_SHA=self.head, FACTORY_PAT_PRESENT="true"),
            capture_output=True,
            text=True,
            check=True,
        )
        for linha in saida.stdout.splitlines():
            if linha.startswith("-m scripts.fabrica.atualiza_pr "):
                with (
                    patch.object(pr, "GitHub", return_value=self.cliente),
                    patch.dict(os.environ, GH_REPO="a/b", BASE_REF="main"),
                ):
                    pr.main(*linha.split()[2:])
            else:
                self.editar(*linha.split())

    def test_conflito_bloqueado_volta_a_revisao(self):
        self.iniciar()
        self.publicar_resolucao(self.head, self.base, self.novo)
        self.item["head"]["sha"] = self.novo
        pr.pedir_revisao(self.cliente, 1, "ramo-1", self.novo)
        self.assertEqual(pr.etiquetas(self.item), {REVISAO})
        self.assertEqual(self.escritas, [{BLOQUEIO, ATIVA}, {ATIVA}, {ATIVA, REVISAO}, {REVISAO}])

    def test_falha_volta_com_motivo(self):
        self.iniciar()
        api = Plataforma()
        api.pr = self.item
        api.repositorio = self.cliente.repo
        with (
            patch.object(pr, "Cliente", return_value=api),
            patch.object(api, "todas", return_value=[]),
            patch.object(
                api,
                "pedir",
                side_effect=lambda metodo, rota, dados=None: (
                    self.item if metodo == "GET" else api.comentarios.append(dados)
                ),
            ),
        ):
            pr.bloquear(1, self.head, self.base)
        self.assertEqual(pr.etiquetas(self.item), {BLOQUEIO})
        self.assertIn("falha ao atualizar", api.comentarios[0]["body"])

    def test_bloqueio_novo_impede_push(self):
        self.iniciar()
        self.item["labels"].append({"name": BLOQUEIO})
        self.publicar_resolucao(self.head, self.base, self.novo).assert_called_once_with(adiado="true")
        self.assertEqual(self.remoto(1), self.head)

    def test_decisao_durante_a_atualizacao_prevalece(self):
        self.iniciar()
        self.item["labels"].append({"name": PESSOA})
        self.publicar_resolucao(self.head, self.base, self.novo).assert_called_once_with(adiado="true")
        with patch.object(pr, "Cliente") as cliente:
            cliente.return_value.repositorio = self.cliente.repo
            cliente.return_value.pedir.return_value = self.item
            pr.bloquear(1, self.head, self.base)
        self.assertEqual(pr.etiquetas(self.item), {PESSOA})


class Troca(unittest.TestCase):
    def test_retirada_do_bloqueio_nao_mescla_nem_dispara_trabalho(self):
        api = Plataforma()
        with (
            patch.object(passo.entrada, "permissao_por_id", return_value="write"),
            patch.object(passo, "exigir") as executar,
        ):
            for nomes in ({ATIVA, BLOQUEIO}, {ATIVA}, {ATIVA, REVISAO}, {REVISAO}):
                api.pr["labels"] = [{"name": t} for t in nomes]
                passo.automatico(api, 12, "unlabeled", HEAD)
            executar.assert_not_called()

    def test_fluxos_usam_a_troca_unica(self):
        for arquivo in (RAIZ / ".github/workflows").glob("agent-*.yml"):
            self.assertNotIn("--add-label", arquivo.read_text(), arquivo)
        for arquivo in (RAIZ / "scripts/fabrica").glob("*.py"):
            if not arquivo.name.startswith("test_") and arquivo.name != "estado.py":
                self.assertNotIn("--add-label", arquivo.read_text(), arquivo)

    def test_conserto_e_atualizador_sao_serializados(self):
        for nome, campo in (("update-branch", "inputs.pr"), ("implement-pr", "github.event.pull_request.number")):
            topo = jobs(nome)[0].split("jobs:")[0]
            self.assertIn("format('agent-mutate-pr-{0}', " + campo + ")", topo)
            self.assertIn("cancel-in-progress: false", topo)
