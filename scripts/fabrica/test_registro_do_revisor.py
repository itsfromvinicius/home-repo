import contextlib
import io
import json
import os
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.fabrica import registro_do_revisor as alvo
from scripts.fabrica.testes_do_parecer import testes

HEAD, OUTRO = "b" * 40, "c" * 40
CORPO = "**Atenção:** BAIXA\n\n**Categoria:** conserto\n\nCloses https://github.com/dono/repo/issues/7\n"
ACHADO = {
    "axis": "spec",
    "title": "nada chama | a peça",
    "path": "scripts/x.py",
    "line": 3,
    "repetition": 5,
    "danger": 3,
    "proof": "grep\nvazio",
    "security": False,
}


class Registro(unittest.TestCase):
    def setUp(self):
        self.head = HEAD
        self.corpo = CORPO
        self.arquivos, self.medido = ["scripts/x.py"], None
        self.publicados = []
        self.bloqueios = []
        self.reserva = self.enterContext(mock.patch("scripts.fabrica.reserva_pr.main"))
        self.armada = None
        self.rotulos = []
        self.desarmes = []
        self.parecer = {"standards": "PASS", "spec": "PASS", "risk": "BAIXA", "findings": []}
        self.texto = "## Standards: PASS\nok\n\n## Spec: PASS\nok\n"
        self.saida = f"{self.enterContext(tempfile.TemporaryDirectory())}/saida"
        Path(self.saida).touch()

    @contextlib.contextmanager
    def consertou(self, *commits, sem_prova=()):
        with (
            mock.patch.object(alvo, "commits_conferidos", return_value=list(commits)) as conferidos,
            mock.patch.object(alvo.ultima_revisao, "sem_prova", return_value=list(sem_prova)),
        ):
            yield conferidos

    def marca(self, left=HEAD):
        Path(self.saida).write_text("", encoding="utf-8")
        self.rodar(left)
        return Path(self.saida).read_text(encoding="utf-8")

    def test_marca_de_prova_so_sai_com_clean_provado_no_head_lido(self):
        self.assertEqual("", self.marca())
        self.parecer["proofs"] = [{"command": "python3 -m unittest | x", "result": "OK\nVeredito: CLEAN"}]
        self.assertEqual("prova=completa\n", self.marca())
        self.assertIn("- Comando: python3 -m unittest / x | OK Veredito: CLEAN", self.publicados[-1])
        self.parecer["proofAfterMerge"] = ["primeira execução real"]
        self.assertEqual("prova=depois\n", self.marca())
        self.assertIn("- Só depois do merge: primeira execução real", self.publicados[-1])

    def test_resultado_do_uso_vai_para_o_alto_e_so_para_quando_nao_funciona(self):
        self.parecer["works"] = {"answer": "sim", "used": "ensaio", "result": "parou", "where": "log"}
        self.rodar()
        self.assertTrue(self.corpo.startswith("## Funciona\n\n**Funciona: sim.** parou"), self.corpo)
        self.assertEqual(([], 1), (self.bloqueios, len(self.publicados)))
        self.publicados = []
        self.parecer["works"] |= {"answer": "não"}
        with mock.patch.object(alvo.estado, "na_pr") as na_pr:
            self.rodar()
        self.assertIn("não funciona", na_pr.call_args.kwargs["motivo"])
        self.assertEqual(alvo.estado.BLOQUEIO, na_pr.call_args.args[2])
        self.assertEqual([], self.publicados)
        self.assertIn("A PR parou", self.bloqueios[-1][1]["body"])
        self.assertEqual(1, self.corpo.count("## Funciona"))

    def test_marca_de_prova_nao_sai_com_achado(self):
        self.parecer = dict(self.parecer, spec="CHANGES REQUESTED", findings=[ACHADO])
        self.parecer["proofs"] = [{"command": "x", "result": "OK"}]
        self.texto = self.texto.replace("Spec: PASS", "Spec: CHANGES REQUESTED")
        self.assertEqual("", self.marca())

    def test_arquivo_grave_so_ganha_a_marca_com_o_teste_medido_e_o_registro_guarda_os_resultados(self):
        self.arquivos = ["scripts/freios/graves.py"]
        self.parecer["proofs"] = [{"command": "x", "result": "OK"}]
        teste = "scripts.test_conta.Conta.test_dobro"
        for ponta, antes, marca in (
            (HEAD, "passou", ""),
            (OUTRO, "asserção", ""),
            (HEAD, "asserção", "prova=completa\n"),
        ):
            with self.subTest(ponta=ponta[0], antes=antes):
                provas = {teste: {"antes": antes, "depois": "passou", "saida": ""}}
                self.medido = {"ponta": ponta, "provados": [], "provas": provas}
                self.assertEqual(marca, self.marca())
        linha = f"- Comando: python3 -m unittest {teste} | sem a mudança: asserção | com a mudança: passou"
        self.assertIn(f"Provas medidas pelo script:\n{linha}", self.publicados[-1])

    def gravar(self, dados):
        self.assertEqual(self.head, dados["commit_id"])
        self.assertEqual("COMMENT", dados["event"])
        self.publicados.append(dados["body"])

    def pedir(self, metodo, caminho, dados=None):
        if metodo == "PATCH":
            self.assertEqual("pulls/12", caminho)
            self.corpo = dados["body"]
            return None
        if metodo == "DELETE":
            return self.bloqueios.append((caminho, None))
        if metodo == "POST" and caminho.startswith("issues/"):
            return self.bloqueios.append((caminho, dados))
        if metodo == "POST":
            self.assertEqual("pulls/12/reviews", caminho)
            return self.gravar(dados)
        return {
            "pulls/12": {
                "body": self.corpo,
                "head": {"sha": self.head},
                "user": {"login": "dono"},
                "auto_merge": self.armada,
                "labels": [{"name": "agent:in-progress"}],
            },
            "pulls/12/files": [{"filename": nome} for nome in self.arquivos],
            "pulls/12/reviews": [{"body": um, "author_association": "OWNER"} for um in self.publicados],
            "issues/12/comments": [],
            "actions/runs/9": {},
        }[caminho.split("?")[0]]

    def processo(self, comando, **_):
        if comando[0] == "gh":
            self.assertEqual([], self.publicados)
            return self.desarmes.append(comando)
        with (
            contextlib.redirect_stdout(io.StringIO()) as dito,
            mock.patch.object(sys, "argv", comando[2:]),
            mock.patch.dict(os.environ, GITHUB_REPOSITORY="dono/repo", GITHUB_TOKEN="x"),
            self.assertRaises(SystemExit),
        ):
            runpy.run_module(comando[2], run_name="__main__")
        return mock.Mock(stdout=dito.getvalue())

    def rodar(self, left=HEAD):
        ambiente = {"PR_NUMBER": "12", "HEAD_SHA": HEAD, "LEFT_SHA": left, "GITHUB_RUN_ID": "9"}
        ambiente["GITHUB_OUTPUT"] = self.saida
        ambiente |= {"GITHUB_REPOSITORY": "dono/repo", "GITHUB_TOKEN": "x", "RUN_URL": "https://example.org/run/9"}
        with tempfile.TemporaryDirectory() as pasta:
            dados = getattr(self, "comentarios", {"commit_id": left})
            if dados is not None:
                Path(pasta, "review-comments.json").write_text(json.dumps(dados), encoding="utf-8")
            Path(pasta, "review-findings.json").write_text(json.dumps(self.parecer), encoding="utf-8")
            Path(pasta, "review-verdict.md").write_text(self.texto, encoding="utf-8")
            if self.medido:
                Path(pasta, alvo.ultima_revisao.NOME).write_text(json.dumps(self.medido), encoding="utf-8")
            with (
                mock.patch.object(alvo, "ACHADOS", f"{pasta}/achados.json"),
                mock.patch.object(alvo.Cliente, "pedir", side_effect=self.pedir),
                mock.patch.object(alvo, "subprocess", mock.Mock(run=self.processo)),
            ):
                return alvo.registrar(ambiente, Path(pasta))

    def test_rascunho_da_fabrica_sem_parecer_falha_e_pr_fora_do_laco_nao_publica(self):
        repo = "dono/repo"
        pr = {
            "draft": True,
            "labels": [],
            "state": "open",
            "base": {"ref": "main", "repo": {"default_branch": "main"}},
            "head": {"ref": "agent/issue-7-99", "repo": {"full_name": repo}},
            "body": "Built unattended by [this run](https://github.com/dono/repo/actions/runs/99).",
        }
        cliente = mock.Mock(repositorio=repo)
        cliente.pedir.return_value = pr
        with (
            mock.patch.object(alvo, "Cliente", return_value=cliente),
            mock.patch.object(alvo, "registrar") as registrar,
        ):
            registrar.side_effect = alvo.Recusa("sem parecer")
            self.assertEqual(1, alvo.main({"PR_NUMBER": "12"}))
            registrar.side_effect = None
            registrar.return_value = "Registro publicado."
            self.assertEqual(0, alvo.main({"PR_NUMBER": "12"}))
            registrar.reset_mock()
            pr["head"]["ref"] = "pi/outra"
            self.assertEqual(0, alvo.main({"PR_NUMBER": "12"}))
            registrar.assert_not_called()
            registrar.side_effect = alvo.Recusa("sem parecer")
            pr.update(draft=False, labels=[{"name": "needs-a-human"}])
            registrar.reset_mock()
            self.assertEqual(0, alvo.main({"PR_NUMBER": "12"}))
            registrar.assert_not_called()
            pr["labels"] = []
            self.assertEqual(1, alvo.main({"PR_NUMBER": "12"}))
            registrar.assert_called_once()

    def test_o_registro_usa_o_autor_da_pr(self):
        ambiente = {"PR_NUMBER": "12", "HEAD_SHA": HEAD, "GITHUB_RUN_ID": "9", "PR_AUTHOR": "outro"}
        with mock.patch.object(alvo.subprocess, "run") as executar:
            alvo.registrador(ambiente, self.parecer)
            comando = executar.call_args.args[0]
            self.assertEqual("outro", comando[comando.index("--autor") + 1])

    def test_sem_achado_publica_clean_no_head_exato(self):
        self.rodar()
        self.assertEqual(1, len(self.publicados))
        self.assertIn(
            f"Veredito: CLEAN\nHead: {HEAD}\nAutor: agent-implement\nRevisor: agent-review", self.publicados[0]
        )

    def test_produto_vem_do_parecer_e_nao_se_presume_nao(self):
        for valor in (None, "não", "sim", "dúvida"):
            if valor:
                self.parecer["product"] = valor
                self.parecer["requiresHuman"] = "não" if valor == "sim" else "sim"
            self.publicados = []
            self.rodar()
            self.assertIn(f"Muda o produto: {valor or 'dúvida'}", self.publicados[0])
            esperado = self.parecer.get("requiresHuman", "dúvida")
            self.assertIn(f"Exige pessoa: {esperado}", self.publicados[0])

    def test_door_e_blast_radius_do_revisor_vao_ao_registro_e_a_falta_conta_como_grave(self):
        self.rodar()
        self.assertIn("Door: one-way\nBlast Radius: grande\n", self.publicados[0])
        self.parecer.update(door="two-way", blastRadius="pequeno", doorProof="git revert volta tudo")
        self.publicados = []
        self.rodar()
        self.assertIn("Door: two-way\nBlast Radius: pequeno\n", self.publicados[0])
        self.assertIn("Prova da porta e do alcance: git revert volta tudo", self.publicados[0])

    def test_registro_nao_desarma_auto_merge(self):
        self.rodar()
        self.assertEqual([], self.desarmes)
        self.publicados, self.armada = [], {"merge_method": "merge"}
        self.rodar()
        self.assertEqual([], self.desarmes)
        self.assertEqual(1, len(self.publicados))

    def test_mudancas_pedidas_publica_findings(self):
        self.parecer |= {"spec": "CHANGES REQUESTED", "findings": [ACHADO]}
        self.texto = self.texto.replace("Spec: PASS", "Spec: CHANGES REQUESTED")
        self.rodar()
        self.assertIn("Veredito: FINDINGS", self.publicados[0])
        self.assertIn(
            "scripts/x.py:3 | nada chama / a peça | Repetição: 5 | Perigo: 3 | Nota: 15 | Prova: grep vazio",
            self.publicados[0],
        )

    def test_conserto_comum_do_revisor_segue_com_clean_na_ponta_e_origem(self):
        self.head = OUTRO
        self.parecer.update(product="sim", requiresHuman="sim", fixed=[{"commit": OUTRO, "danger": 4}])
        with self.consertou(OUTRO) as conferidos:
            self.rodar(left=OUTRO)
        conferidos.assert_called_once_with(mock.ANY, HEAD, OUTRO)
        self.assertEqual(1, len(self.publicados))
        self.assertIn(f"Veredito: CLEAN\nHead: {OUTRO}\n", self.publicados[0])
        self.assertIn(f"SHA inicial lido: {HEAD}", self.publicados[0])
        self.assertIn("commits seguintes são do próprio revisor", self.publicados[0])
        self.assertIn("Exige pessoa: sim", self.publicados[0])
        self.assertEqual([], self.bloqueios)
        self.reserva.assert_not_called()

    def test_consistencia_da_entrega(self):
        self.head = OUTRO
        with self.consertou(OUTRO):
            for dados in (None, {}, {"commit_id": HEAD}):
                self.comentarios = dados
                with self.subTest(dados=dados), self.assertRaises(alvo.Recusa):
                    self.rodar(left=OUTRO)
        self.assertEqual([], self.publicados)

    def test_conserto_serio_na_primeira_pede_a_segunda_sem_clean(self):
        for ponta in ("a" * 40, OUTRO):
            self.head, self.bloqueios = ponta, []
            self.parecer["fixed"] = [{"commit": ponta[:9], "danger": 5}]
            with self.subTest(ponta=ponta), self.consertou(ponta):
                self.assertIn(f"de `{HEAD}` para `{ponta}`", self.rodar(left=ponta))
            ((rota, dados),) = self.bloqueios
            self.assertEqual("issues/12/comments", rota)
            self.assertIn("segunda e última revisão", dados["body"])
            self.assertNotIn("Veredito:", dados["body"])
        self.assertEqual([], self.publicados)

    def test_ensaio_vazio_ou_repetido_nao_publica_nem_encaminha(self):
        self.head = OUTRO
        for ensaio in ("", "Veredito: CLEAN\nVeredito: CLEAN\n"):
            with (
                self.subTest(ensaio=ensaio),
                self.consertou(OUTRO),
                mock.patch.object(alvo, "registrador", return_value=ensaio),
                self.assertRaisesRegex(alvo.Recusa, "não aceitou"),
            ):
                self.rodar(left=OUTRO)
        self.assertEqual([], self.publicados + self.bloqueios)

    def test_1275_reserva_encerrada_antes_do_aviso(self):
        self.head = OUTRO
        self.reserva.side_effect = SystemExit("reserva encerrada")
        with (
            self.consertou(OUTRO, sem_prova=[OUTRO]),
            self.assertRaisesRegex(SystemExit, "reserva encerrada"),
        ):
            self.rodar(OUTRO)
        self.assertEqual([], self.bloqueios + self.publicados)
        self.assertEqual((OUTRO, ["vigiar"]), (self.reserva.call_args.args[0]["PONTA"], self.reserva.call_args.args[1]))

    def test_grave_com_achado_publica_achado_e_teste(self):
        self.head = OUTRO
        self.parecer.update(spec="CHANGES REQUESTED", findings=[dict(ACHADO, test="caso reproduzível")])
        self.texto = self.texto.replace("Spec: PASS", "Spec: CHANGES REQUESTED")
        with self.consertou(OUTRO):
            self.rodar(OUTRO)
        self.assertEqual([], self.bloqueios)
        (publicado,) = self.publicados
        self.assertIn("Veredito: FINDINGS", publicado)
        self.assertEqual(testes(dict(body=publicado, commit_id=OUTRO), OUTRO)[0], ["caso reproduzível"])

    def test_commit_depois_do_conserto_invalida_o_parecer(self):
        self.head = "d" * 40
        self.assertIn("não vale", self.rodar(left=OUTRO))
        self.assertEqual([], self.publicados)

    def test_conserto_com_pendencia_ou_contradicao_nao_ganha_clean(self):
        self.head = OUTRO
        self.parecer["findings"] = [ACHADO]
        with self.consertou(OUTRO):
            with self.assertRaises(alvo.Recusa):
                self.rodar(left=OUTRO)
            self.parecer["spec"] = "CHANGES REQUESTED"
            self.texto = self.texto.replace("Spec: PASS", "Spec: CHANGES REQUESTED")
            self.assertEqual([], self.publicados)
            self.parecer["findings"][0] = dict(ACHADO, test="caso reproduzível")
            self.rodar(left=OUTRO)
        (publicado,) = self.publicados
        casos, _ = testes(dict(body=publicado, commit_id=OUTRO), OUTRO)
        self.assertEqual(["caso reproduzível"], casos)

    def test_testes_no_parecer_sem_expor_seguranca(self):
        comum = {**ACHADO, "test": "import unittest"}
        reservado = {**ACHADO, "security": True, "test": "reservado"}
        self.parecer |= {"spec": "CHANGES REQUESTED", "findings": [comum, reservado]}
        self.texto = self.texto.replace("Spec: PASS", "Spec: CHANGES REQUESTED")
        self.rodar()
        self.assertRegex(self.publicados[0], r"Testes propostos: 1/2; SHA256: [a-f0-9]{64}")
        self.assertIn("import unittest", self.publicados[0])
        self.assertNotIn("reservado", self.publicados[0])
        casos, _ = testes({"body": self.publicados[0], "commit_id": HEAD}, HEAD)
        self.assertEqual(["import unittest", None], casos)

    def test_achado_reservado_pelo_registro_tambem_omite_o_teste(self):
        sensivel = {**ACHADO, "title": "permissão", "test": "caso reservado"}
        self.parecer |= {"spec": "CHANGES REQUESTED", "findings": [sensivel]}
        self.texto = self.texto.replace("Spec: PASS", "Spec: CHANGES REQUESTED")
        self.rodar()
        self.assertIn("Achado 1: segurança", self.publicados[0])
        self.assertNotIn("caso reservado", self.publicados[0])
        self.assertIn("Testes propostos: 0/1", self.publicados[0])

    def test_uma_nota_preserva_origem_e_testes(self):
        self.parecer["findings"] = [{**ACHADO, "repetition": 1, "test": "import unittest"}]
        ambiente = dict(HEAD_SHA=HEAD, LEFT_SHA=OUTRO, PR_NUMBER="12", GITHUB_RUN_ID="9")
        with tempfile.TemporaryDirectory() as pasta, mock.patch.object(alvo.subprocess, "run") as executar:
            with mock.patch.object(alvo, "ACHADOS", f"{pasta}/achados.json"):
                alvo.registrador(ambiente, self.parecer, "--publicar")
            comando = executar.call_args.args[0]
            self.assertEqual(1, comando.count("--nota"))
            nota = Path(comando[comando.index("--nota") + 1]).read_text(encoding="utf-8")
            self.assertIn(f"SHA inicial lido: {HEAD}", nota)
            self.assertIn("Testes propostos: 1/1", nota)

    def test_head_que_mudou_durante_a_revisao_nao_recebe_registro(self):
        self.head = OUTRO
        self.assertIn("não vale", self.rodar())
        self.assertEqual([], self.publicados)

    def test_parecer_que_se_contradiz_ou_sem_secao_nao_vira_registro(self):
        for texto in (
            "## Standards: PASS\n",
            self.texto.replace("Spec: PASS", "Spec: CHANGES REQUESTED"),
            "",
            self.texto * 2,
        ):
            self.texto = texto
            with self.assertRaises(alvo.Recusa):
                self.rodar()
        self.texto = "## Standards: PASS\n\n## Spec: PASS\n"
        self.parecer["findings"] = [ACHADO]
        with self.assertRaises(alvo.Recusa):
            self.rodar()
        self.parecer |= {"findings": [], "spec": "CHANGES REQUESTED"}
        with self.assertRaises(alvo.Recusa):
            self.rodar()
        self.assertEqual([], self.publicados)

    def test_achado_de_seguranca_sai_sem_detalhe(self):
        self.parecer |= {"spec": "CHANGES REQUESTED", "findings": [{**ACHADO, "security": True}]}
        self.texto = self.texto.replace("Spec: PASS", "Spec: CHANGES REQUESTED")
        self.rodar()
        self.assertNotIn("nada chama", self.publicados[0])

    def test_troca_durante_a_publicacao(self):
        gravar = self.gravar

        def mudar(dados):
            gravar(dados)
            self.head = OUTRO

        with mock.patch.object(self, "gravar", mudar), self.assertRaises(alvo.Recusa):
            self.rodar()

    def test_registro_que_nao_aparece_na_pr_e_erro(self):
        with mock.patch.object(self, "gravar", lambda *_: None), self.assertRaises(alvo.Recusa):
            self.rodar()


if __name__ == "__main__":
    unittest.main()
