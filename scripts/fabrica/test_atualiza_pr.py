import os
import subprocess
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import atualiza_git as arvore
from scripts.fabrica import atualiza_pr as pr
from scripts.fabrica.apoio_atualiza_pr import AGORA, AUTOMATICO, MANUAL, REPO, AtualizaLocal


class AtualizaTest(AtualizaLocal):
    def test_sem_conflito_a_main_avanca_sem_mudar_nenhum_head(self):
        estados = ("BEHIND", "BLOCKED", "UNSTABLE", "HAS_HOOKS", "UNKNOWN", "CLEAN", "DRAFT")
        heads = {n: self.abrir(n, estado=estado) for n, estado in enumerate(estados, 1)}
        self.principal()
        with patch("builtins.print") as log:
            self.assertEqual(self.rodada(), [])
        for n, head in heads.items():
            self.assertEqual(self.remoto(n), head)
            self.assertIsNone(pr.selecionar(self.cliente, n, MANUAL))
        log.assert_any_call("#1: atualização pulada: sem conflito confirmado pelo GitHub (BEHIND)")
        self.gh.assert_not_called()

    def test_todos_os_conflitos_sao_despachados_inclusive_etiqueta_que_sobrou(self):
        limpa = self.abrir(1)
        conflitos = [
            self.abrir(n, "compartilhado.txt", estado="DIRTY", etiquetas=(pr.ROTULO, "agent:blocked"))
            for n in range(2, 6)
        ]
        self.principal("compartilhado.txt")
        self.gh.side_effect = [subprocess.CalledProcessError(1, "gh"), "", "", ""]
        self.rodada()
        self.assertEqual(self.remoto(1), limpa)
        self.assertEqual([self.remoto(n) for n in range(2, 6)], conflitos)
        self.assertEqual([chamada.args[-1] for chamada in self.gh.call_args_list], [f"pr={n}" for n in range(2, 6)])
        self.assertTrue(
            all(
                chamada.args[:7] == ("workflow", "run", "agent-update-branch.yml", "--repo", REPO, "--ref", "main")
                for chamada in self.gh.call_args_list
            )
        )

    def test_despacho_do_bot_so_e_aceito_na_main_em_tudo(self):
        self.abrir(1, "compartilhado.txt", estado="DIRTY")
        self.principal("compartilhado.txt")
        self.assertEqual(pr.selecionar(self.cliente, 1, AUTOMATICO)["conflito"], "true")
        for pedido, modo in (
            (AUTOMATICO, False),
            ((pr.BOT, "push", MANUAL[2]), True),
            ((pr.BOT, MANUAL[1], "refs/heads/fora"), True),
            ((pr.BOT, MANUAL[1], "refs/tags/main"), True),
            (("estranho", *MANUAL[1:]), True),
        ):
            with self.subTest(pedido=pedido, tudo=modo), self.assertRaises(arvore.Recusa):
                pr.selecionar(self.cliente, 1, pedido, modo)

    def test_consumir_etiqueta_exige_que_quem_pos_tenha_escrita(self):
        self.abrir(1, etiquetas=(pr.ROTULO,), etiqueta_autorizada=True, estado="DIRTY")
        self.abrir(2, etiquetas=(pr.ROTULO,), estado="DIRTY")
        self.principal()
        with patch.object(pr, "saida") as saida:
            self.assertEqual(pr.selecionar(self.cliente, 1, MANUAL)["numero"], 1)
            saida.assert_called_once_with(consumir="true")
            saida.reset_mock()
            self.assertEqual(pr.selecionar(self.cliente, 2, AUTOMATICO)["numero"], 2)
            saida.assert_not_called()

    def test_busca_quem_pos_a_etiqueta_atual_em_vez_da_primeira(self):
        cliente = pr.GitHub(REPO, "main")
        evento = {"event": "labeled", "label": {"name": pr.ROTULO}}
        for ator, esperado in (("intruso", False), ("mantenedor", True)):
            eventos = [evento | {"actor": {"login": nome}} for nome in ("mantenedor", ator)]
            with (
                patch.object(pr, "api", return_value=[eventos]),
                patch.object(cliente, "autorizar", return_value=esperado) as permissao,
            ):
                self.assertIs(cliente.pedido_por_etiqueta(7), esperado)
                permissao.assert_called_once_with(ator)

    def test_fork_pronta_e_ocupada_nao_andam(self):
        fork = self.abrir(1, origem="outro/projeto", estado="DIRTY")
        pronta = self.abrir(2, estado="CLEAN")
        ocupada = self.abrir(3, etiquetas=("agent:review",), estado="DIRTY")
        self.principal()
        self.assertEqual(self.rodada(), [])
        self.assertEqual([self.remoto(n) for n in range(1, 4)], [fork, pronta, ocupada])

    def test_clean_registrado_bloqueia_push_mesmo_com_estado_behind(self):
        head = self.abrir(1)
        self.principal()
        self.cliente.prs[1]["clean"] = head
        self.assertEqual(self.rodada(), [])
        self.assertEqual(self.remoto(1), head)
        with patch.object(pr, "saida"):
            self.assertIsNone(pr.selecionar(self.cliente, 1, MANUAL))

    def test_needs_a_human_persiste_quando_a_main_avanca(self):
        head = self.abrir(1, "compartilhado.txt", estado="DIRTY", etiquetas=("needs-a-human", "agent:blocked"))
        anterior = self.principal("compartilhado.txt")
        self.cliente.prs[1]["falhou"] = (head, anterior)
        self.principal("mais-novo.txt")
        self.assertEqual(self.rodada(), [])
        self.gh.assert_not_called()
        with patch.object(pr, "saida"):
            self.assertIsNone(pr.selecionar(self.cliente, 1, MANUAL))

    def test_publicador_recusa_pr_fechada_depois_da_selecao(self):
        head = self.abrir(1, estado="DIRTY")
        base = self.principal()
        with patch.object(pr, "saida") as saida, patch.dict(os.environ, FACTORY_PAT="sintetica", PR_NUMBER="1"):
            selecao = pr.selecionar(self.cliente, 1, MANUAL)
            self.assertIsNotNone(selecao)
            novo = arvore.merge_limpo(head, base)
            item = self.cliente.prs[1]
            item["state"] = "closed"
            pr.publicar(self.cliente, "ramo-1", (head, base), novo)
            saida.assert_called_once_with(adiado="true")
            saida.reset_mock()
            item.update(state="open", labels=[{"name": "agent:in-progress"}, {"name": "do-not-merge"}])
            pr.publicar(self.cliente, "ramo-1", (head, base), novo)
            saida.assert_called_once_with(adiado="true")
            self.assertEqual(self.remoto(1), head)
            saida.reset_mock()
            item["labels"].pop()
            pr.publicar(self.cliente, "ramo-1", (head, base), novo)
            saida.assert_called_once_with(enviado="true")
            self.assertEqual(self.remoto(1), novo)

    def verificar_avanco_da_main(self, arquivo, novo_conflito):
        head, base, novo = self.preparar_resolucao()
        base_atual = self.principal(arquivo, "outro avanço na main")
        self.publicar_resolucao(head, base, novo).assert_called_once_with(enviado="true")
        self.assertEqual(self.remoto(1), novo)
        self.assertEqual(self.pais(1), [head, base])
        proximo = arvore.merge_limpo(novo, base_atual)
        if novo_conflito:
            self.assertIs(proximo, False)
        else:
            self.assertEqual(arvore.git("show", "-s", "--format=%P", proximo).split(), [novo, base_atual])

    def test_publica_resolucao_se_a_main_avancou_sem_novo_conflito(self):
        self.verificar_avanco_da_main("outro.txt", False)

    def test_publica_resolucao_se_a_main_avancou_com_novo_conflito(self):
        self.verificar_avanco_da_main("compartilhado.txt", True)

    def test_publica_so_quando_a_base_resolvida_continua_na_main(self):
        head, base, novo = self.preparar_resolucao()
        arvore.git("--git-dir", self.url, "update-ref", "refs/heads/main", self.raiz, base)
        self.publicar_resolucao(head, base, novo).assert_called_once_with(adiado="true")
        self.assertEqual(self.remoto(1), head)

    def test_rodada_so_despacha_conflito_se_main_avanca_no_meio(self):
        limpa = self.abrir(1)
        conflito = self.abrir(2, "compartilhado.txt", estado="DIRTY")
        self.principal("compartilhado.txt")
        fila = pr.preparar(self.cliente, AGORA)
        self.principal("depois.txt")
        pr.despachar_conflitos(self.cliente, fila)
        self.assertEqual(pr.aplicar(self.cliente, fila, "sintetica"), [])
        self.assertEqual(self.remoto(1), limpa)
        self.assertEqual(self.remoto(2), conflito)
        self.gh.assert_called_once_with(
            "workflow", "run", "agent-update-branch.yml", "--repo", REPO, "--ref", "main", "-f", "pr=2"
        )

    def test_rodada_rele_clean_antes_de_enviar_um_merge_ja_preparado(self):
        head = self.abrir(1, estado="DIRTY")
        self.principal()
        fila = pr.preparar(self.cliente, AGORA)
        self.assertEqual(len(fila), 1)
        self.cliente.prs[1]["clean"] = head
        self.assertEqual(pr.aplicar(self.cliente, fila, "sintetica"), [])
        self.assertEqual(self.remoto(1), head)

    def test_registro_clean_exige_head_exato_e_revisor_independente(self):
        head = self.abrir(1)
        item = self.cliente.prs[1] | {"user": {"login": "autor-sintetico"}}
        registro = "Veredito: CLEAN\nHead: {}\nAutor: autor-sintetico\nRevisor: revisora-sintetica\nRisco: BAIXA"
        cliente = pr.GitHub(REPO, "main")
        for associado, sha, esperado in (("OWNER", head, True), ("OWNER", self.raiz, False), ("NONE", head, False)):
            comentario = {"author_association": associado, "body": registro.format(sha)}
            with (
                self.subTest(associado=associado, sha=sha),
                patch.object(pr, "api", side_effect=[[[comentario]], [[]]]),
            ):
                self.assertEqual(cliente.clean_registrado(item), esperado)

    def test_listagem_falha_alto(self):
        falha = subprocess.CalledProcessError(1, ["gh", "api"])
        with patch.object(self.cliente, "listar", side_effect=falha), self.assertRaises(subprocess.CalledProcessError):
            self.rodada()

    def test_em_dia_nao_mexe(self):
        base = self.principal()
        head = self.abrir(1, ponto=base, estado="DIRTY")
        self.assertEqual(self.rodada(), [])
        self.assertEqual(self.remoto(1), head)
        self.gh.assert_not_called()

    def test_push_recusado_nao_trava_o_seguinte(self):
        recusada = self.abrir(1, estado="DIRTY")
        aceita = self.abrir(2, estado="DIRTY")
        base = self.principal()
        hook = Path(self.url) / "hooks" / "update"
        hook.write_text('#!/bin/sh\n[ "$1" != refs/heads/ramo-1 ]\n', encoding="utf-8")
        hook.chmod(0o700)
        self.assertEqual(len(self.rodada()), 1)
        self.assertEqual(self.remoto(1), recusada)
        self.assertEqual(self.pais(2), [aceita, base])

    def test_head_andou_entre_leitura_e_push_mesmo_com_fast_forward_possivel(self):
        head = self.abrir(1)
        base = self.principal()
        novo = arvore.merge_limpo(head, base)
        arvore.git("push", self.url, f"{novo}:refs/heads/ramo-1")
        with self.assertRaises(arvore.RamoAndou):
            arvore.empurrar((self.url, "ramo-1"), head, novo, "credencial-sintetica")

    def test_push_trava_o_sha_anunciado_depois_da_primeira_leitura(self):
        head = self.abrir(1)
        base = self.principal()
        novo = arvore.merge_limpo(head, base)
        arvore.git("--git-dir", self.url, "update-ref", "refs/heads/ramo-1", base, head)
        with patch.object(arvore, "remoto", return_value=head), self.assertRaises(arvore.Recusa):
            arvore.empurrar((self.url, "ramo-1"), head, novo, "credencial-sintetica")
        self.assertEqual(self.remoto(1), base)

    def test_entrega_transporta_merge_resolvido_e_recusa_trabalho_pendente(self):
        head = self.abrir(1, "compartilhado.txt", estado="DIRTY")
        base = self.principal("compartilhado.txt")
        arvore.git("checkout", "-q", "ramo-1")
        self.assertEqual(arvore.rodar("merge", "--no-edit", base).returncode, 1)
        with self.assertRaisesRegex(arvore.Recusa, "andamento"):
            arvore.conferir_pasta(head, base)
        novo = self.commit("compartilhado.txt", "PR 1\nmain andou")
        arvore.conferir_pasta(head, base)
        pasta = Path("entrega").absolute()
        pasta.mkdir()
        arvore.git("bundle", "create", str(pasta / "merge.bundle"), "HEAD", f"^{head}", f"^{base}")
        with patch.object(pr, "saida") as saida:
            pr.conferir_entrega(pasta, head, base)
        saida.assert_called_once_with(novo=novo)
        with self.assertRaisesRegex(arvore.Recusa, "fora do commit"):
            arvore.conferir_pasta(head, base)

    def test_modo_limpas_nunca_chama_o_agente(self):
        limpa = self.abrir(1)
        conflito = self.abrir(2, "compartilhado.txt", estado="DIRTY", etiquetas=(pr.ROTULO,))
        self.principal("compartilhado.txt")
        with patch.object(pr, "saida"):
            self.assertIsNone(pr.selecionar(self.cliente, 2, MANUAL, False))
        self.cliente.prs[2]["labels"] = []
        self.gh.return_value = '{"login": "publicador"}'
        fila = pr.preparar(self.cliente, AGORA, conflitos=False)
        with patch.object(pr.atualiza_aviso, "ja_comentou", return_value=True):
            enviados = pr.aplicar(self.cliente, fila, "credencial-sintetica")
        self.assertEqual(enviados, [])
        self.assertEqual(self.remoto(1), limpa)
        self.assertEqual(self.remoto(2), conflito)
        self.assertNotIn("workflow", [c.args[0] for c in self.gh.call_args_list])

    def test_verificador_recusa_workflow_marcador_e_commit_extra(self):
        head = self.abrir(1, ".github/workflows/teste.yml")
        base = self.principal()
        with self.assertRaisesRegex(arvore.Recusa, "idêntica"):
            arvore.conferir(head, base, arvore.merge_limpo(head, base))
        head = self.abrir(2)
        with self.assertRaisesRegex(arvore.Recusa, "único merge"):
            arvore.conferir(head, base, head)
        head = self.abrir(3, ponto=base)
        head = self.commit("pr.txt", "<<<<<<< HEAD\n=======\n>>>>>>> main")
        base = self.principal("outra.txt")
        with self.assertRaisesRegex(arvore.Recusa, "marcadores"):
            arvore.conferir(head, base, arvore.merge_limpo(head, base))

    def test_esfria_pelo_commit_nao_pela_atividade_e_etiqueta_pula_espera(self):
        metadados = self.abrir(1, estado="DIRTY")
        data = "2026-12-28T11:31:00+00:00"
        recente = self.abrir(2, data=data, estado="DIRTY")
        self.abrir(3, "compartilhado.txt", data=data, estado="DIRTY", etiquetas=(pr.ROTULO,))
        falhou = self.abrir(4, "compartilhado.txt", estado="DIRTY", etiquetas=(pr.ROTULO,))
        limite = self.abrir(5, data="2026-12-28T11:30:00+00:00", estado="DIRTY")
        base = self.principal("compartilhado.txt")
        self.cliente.prs[1]["quando"] = data
        self.cliente.prs[4]["falhou"] = (falhou, base)
        with patch("builtins.print") as log:
            self.assertEqual([plano["numero"] for plano in self.rodada()], [1, 5])
        self.assertEqual(self.pais(1), [metadados, base])
        self.assertEqual(self.remoto(2), recente)
        self.assertEqual(self.remoto(4), falhou)
        self.assertEqual(self.pais(5), [limite, base])
        despachos = [c.args[-1] for c in self.gh.call_args_list if c.args[:2] == ("workflow", "run")]
        self.assertEqual(despachos, ["pr=3"])
        self.gh.assert_any_call("pr", "edit", "2", "--add-label", "agent:conflito")
        log.assert_any_call("#2: atualização pulada: o último commit do ramo tem menos de 30 minutos")
        log.assert_any_call("#4: atualização pulada: a atualização já falhou para este head e esta base")
