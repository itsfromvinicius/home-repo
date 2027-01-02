import os
import subprocess
import textwrap
import unittest
from unittest.mock import patch

from scripts.fabrica import atualiza_pr as pr
from scripts.fabrica import estado, historico_paradas, passo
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
        if args[:2] == ("pr", "comment"):
            self.assertIn("<!-- fabrica:historico-parada -->", args[-1])
            return ""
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

    def test_confirmacao_perdida_so_vale_no_candidato_exato(self):
        self.iniciar()
        enviar = pr.arvore.empurrar

        def perder(*args):
            enviar(*args)
            raise pr.arvore.Recusa("sem resposta")

        with (
            patch.dict(os.environ, BRANCH="ramo-1", NOVO=self.novo, PR_NUMBER="1", FACTORY_PAT="teste"),
            patch.object(pr, "saida") as saida,
            patch.object(pr.arvore, "empurrar", side_effect=pr.arvore.Recusa("sem resposta")) as push,
        ):
            with self.assertRaises(pr.arvore.Recusa):
                pr.enviar(self.cliente, self.head, self.base)
            saida.assert_not_called()
            push.side_effect = perder
            pr.enviar(self.cliente, self.head, self.base)
            saida.assert_called_once_with(enviado="true")
        self.item["head"]["sha"] = self.novo
        pr.pedir_revisao(self.cliente, 1, "ramo-1", self.novo)
        self.assertEqual(pr.etiquetas(self.item), {REVISAO})

    def test_avanco_antes_ou_depois_so_libera_a_reserva(self):
        self.iniciar()
        self.item["head"]["sha"] = "a" * 40
        self.item["labels"].append({"name": PESSOA})
        with patch.object(pr, "Cliente") as cliente:
            cliente.return_value.repositorio = self.cliente.repo
            cliente.return_value.pedir.return_value = self.item
            pr.bloquear(1, self.head, self.base)
            cliente.return_value.pedir.assert_called_once_with("GET", "pulls/1")
        self.assertEqual(self.escritas[-1], {PESSOA})
        self.item["labels"] = [{"name": ATIVA}]
        pr.avisar_falha_da_revisao(self.cliente, 1, "ramo-1", self.novo)
        self.assertEqual(self.escritas[-1], set())

    def test_avanco_do_ramo_devolve_o_bloqueio_que_a_atualizacao_tirou(self):
        motivos = [("Parada", "a revisão pede o chief"), ("Liberação", historico_paradas.TIROU_O_BLOQUEIO)]
        corpos = [historico_paradas.da_fabrica(acao, motivo) for acao, motivo in motivos]
        self.item["head"]["sha"] = "a" * 40
        for lidos, etiquetas in ((corpos, {BLOQUEIO}), (corpos[:1], set())):
            self.item["labels"] = [{"name": ATIVA}]
            with self.subTest(lidos=len(lidos)), patch.object(pr, "Cliente") as cliente:
                cliente.return_value.repositorio = self.cliente.repo
                cliente.return_value.pedir.return_value = self.item
                comentarios = [{"body": corpo, "author_association": "OWNER"} for corpo in lidos]
                cliente.return_value.todas.return_value = comentarios
                pr.bloquear(1, self.head, self.base)
                self.assertEqual(pr.etiquetas(self.item), etiquetas)

    def test_api_atrasada_depois_do_push(self):
        self.iniciar()
        self.publicar_resolucao(self.head, self.base, self.novo)
        avisos = []
        self.gh.side_effect = lambda *a: avisos.append(a) if a[:2] == ("pr", "comment") else self.editar(*a)
        pr.avisar_falha_da_revisao(self.cliente, 1, "ramo-1", self.novo)
        self.assertEqual(pr.etiquetas(self.item), set())
        self.assertIn(self.novo, avisos[0][-1])

    def test_falha_volta_com_motivo(self):
        self.iniciar()
        falhas = [("--remove-label", ATIVA)]

        def falhar(*args):
            if falhas and args[-2:] == falhas[0]:
                falhas.pop()
                raise subprocess.CalledProcessError(1, "gh")
            return self.editar(*args)

        self.gh.side_effect = falhar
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
        self.assertEqual(pr.etiquetas(self.item), {"agent:blocked"})
        self.assertIn("falha ao atualizar", api.comentarios[0]["body"])
        self.assertFalse(falhas)
        comentarios = [[dict(api.comentarios[0], user={"login": pr.BOT})]]
        github = pr.GitHub(self.cliente.repo, "main")
        with (
            patch.object(pr, "api", return_value=comentarios),
            patch.object(self.cliente, "ja_falhou", github.ja_falhou),
        ):
            self.assertIsNone(pr.selecionar(self.cliente, 1, AUTOMATICO))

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
    def test_tipo_unico_conhecido_ou_recusa(self):
        self.assertIsNone(estado.etapa_do_tipo(["agent:research"]))
        self.assertEqual(estado.etapa_do_tipo(["wayfinder:research"]), "agent:research")
        self.assertEqual(estado.etapa_do_tipo(["wayfinder:grilling"]), "entrevista com o dono, fora da Fábrica")
        for tipos in (["wayfinder:bug"], ["wayfinder:outro"], ["wayfinder:research", "wayfinder:grilling"]):
            self.assertEqual(estado.etapa_do_tipo(tipos), "confira o tipo wayfinder: do ticket")

    def test_admissao_desarma_antes_da_reserva(self):
        for pedido in ("agent:implement", REVISAO):
            with self.subTest(pedido=pedido), patch.object(estado, "gh") as gh:
                gh.side_effect = lambda *a, pedido=pedido: "true" if "autoMergeRequest" in a else pedido
                estado.main("pr", "12", ATIVA)
                mudancas = [c.args for c in gh.call_args_list if c.args[1] != "view"]
                self.assertEqual(
                    mudancas,
                    [
                        ("pr", "merge", "12", "--disable-auto"),
                        ("pr", "edit", "12", "--add-label", ATIVA),
                        ("pr", "edit", "12", "--remove-label", pedido),
                    ],
                )

    def test_atividade_desarma_mesmo_com_parecer_limpo(self):
        api = Plataforma()
        api.pr["auto_merge"] = {"enabled": True}
        for nome in ("agent:implement", REVISAO, ATIVA):
            api.pr["labels"] = [{"name": nome}]
            for evento in ("labeled", "edited"):
                with (
                    self.subTest(nome=nome, evento=evento),
                    patch.object(passo.entrada, "permissao_por_id", return_value="write"),
                    patch.object(passo, "exigir") as executar,
                ):
                    passo.automatico(api, 12, evento, HEAD)
                    executar.assert_called_once_with("pr", "merge", "12", "--disable-auto")

    def test_finish_respeita_o_head_e_a_reserva(self):
        for labels, head, alvos in (
            ("agent:review", HEAD, []),
            (ATIVA, "a" * 40, [ATIVA]),
            (ATIVA, HEAD, [BLOQUEIO, ATIVA]),
        ):
            with self.subTest(labels=labels, head=head), patch.object(estado, "gh") as gh:
                gh.side_effect = lambda *a, labels=labels, head=head: labels if a[-1] == ".labels[].name" else head
                estado.main("pr", "1", "falhou", HEAD)
                self.assertEqual([c.args[-1] for c in gh.call_args_list if c.args[1] == "edit"], alvos)

    def test_reserva_exige_transicao_bem_sucedida(self):
        for nome in ("review", "implement-pr", "update-branch"):
            fluxos = jobs(nome)[1]
            self.assertIn("reserva: ${{ steps.reserva.outcome }}", fluxos["liberar"])
            if nome == "update-branch":
                self.assertIn("needs.liberar.outputs.reserva == 'success'", fluxos["publish"])
            else:
                self.assertIn("liberado: ${{ steps.reserva.outputs.liberado }}", fluxos["liberar"])
                self.assertIn("needs.liberar.result != 'success' || needs.liberar.outputs.liberado", fluxos["finish"])
                self.assertIn("LIBERAR: ${{ needs.liberar.result }}", fluxos["finish"])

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
        troca_e_simuladores = {"estado.py", "simulador.py", "mundo_da_pr.py"}
        for arquivo in (RAIZ / "scripts/fabrica").glob("*.py"):
            if not arquivo.name.startswith("test_") and arquivo.name not in troca_e_simuladores:
                self.assertNotIn("--add-label", arquivo.read_text(), arquivo)

    def test_conserto_e_atualizador_sao_serializados(self):
        for nome, campo in (
            ("update-branch", "inputs.pr"),
            ("implement-pr", "github.event.pull_request.number || inputs.numero"),
        ):
            topo = jobs(nome)[0].split("jobs:")[0]
            self.assertIn("format('agent-mutate-pr-{0}', " + campo + ")", topo)
            self.assertIn("cancel-in-progress: false", topo)
