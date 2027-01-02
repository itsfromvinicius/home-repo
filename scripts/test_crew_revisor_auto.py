import contextlib
import io
import json
import os
import shlex
import stat
from pathlib import Path

from scripts.test_crew import CrewCase
from scripts.test_crew_vigia import verde_sem_registro


class ComRevisor(CrewCase):
    def setUp(self):
        super().setUp()
        c = self.crew
        self.auto = c.module("crew_revisor_auto")
        self.uma = c.module("crew_uma_revisao")
        self.prs = c.module("crew_prs")
        self.pr = verde_sem_registro()
        self.lista = [self.pr]
        self.prs.buscar = lambda _: self.lista
        self.uma.chamar_gh = lambda _: json.dumps(
            dict(head=dict(sha=self.pr["headRefOid"]), body="Atenção: PR #45", draft=False, state="open")
        )
        self.uma.head_da_pr = lambda *_: self.pr["headRefOid"]
        self.uma.revisoes_no_github = lambda *_: []
        self.abertos = []
        c.module("crew_agy").subir = self.subir
        repo = dict(short="home", path=self.repo, remote="https://github.com/x/home-repo")
        c.write_text(os.environ["CREW_REPOS"], json.dumps({"home-repo": repo}))
        self.autor = self.add_worker(repo="home-repo", state="idle", model="openai-codex/gpt-6.3-astra")
        self.chave = Path(self.state, "revisor-auto.ligado")
        self.chave.touch()
        self.rodada(0)

    def subir(self, meta, contexto, espera):
        self.abertos.append(meta)
        self.crew.write_text(meta["state_file"], '{"state":"working"}')

    def turno_com_agy_falso(self, meta, *respostas, status="SUCCESS"):
        agy = self.crew.module("crew_agy")
        contas = agy.agy_contas
        casa = os.path.join(self.state, "casa")
        os.makedirs(os.path.join(casa, "bin"), exist_ok=True)
        self.addCleanup(setattr, contas, "CONTAS", contas.CONTAS)
        contas.CONTAS = (casa, casa + "2")
        if not os.path.exists(casa + "2"):
            os.symlink(casa, casa + "2", target_is_directory=True)
        linhas = [json.dumps(dict(event="result", result=dict(status=status, response=r))) for r in respostas]
        executavel = os.path.join(casa, "bin", "agy")
        self.crew.write_text(
            executavel, "#!/bin/sh\n" + "".join("printf '%%s\\n' %s\n" % shlex.quote(x) for x in linhas)
        )
        os.chmod(executavel, os.stat(executavel).st_mode | stat.S_IEXEC)
        argumentos = dict(
            estado=meta["state_file"],
            pasta=os.path.dirname(meta["report"]),
            worktree=self.state,
            modelo="m",
            pedido="p.md",
        )
        with contextlib.redirect_stdout(io.StringIO()):
            agy.main([x for nome, valor in argumentos.items() for x in ("--" + nome, valor)])

    def rodada(self, segundos=300):
        self.clock.sleep(segundos)
        self.auto.concluir()
        self.prs.refresh()

    def avisos(self):
        return self.crew.module("crew_vigia").agrupar(self.events(), set(), {})


class RevisorAuto(ComRevisor):
    def test_unica_reserva_e_aviso_so_com_veredito(self):
        self.rodada()
        self.rodada()
        (meta,) = self.abertos
        self.assertEqual((meta["model"], meta["type"]), ("agy/gemini-4-neon-medium", "review"))
        self.assertIn(self.pr["headRefOid"], meta["request"])
        self.assertEqual(list(self.uma.ler_livro()), ["x/home-repo#12"])
        self.assertFalse(self.avisos())
        self.turno_com_agy_falso(meta, "Veredito: ACHADOS")
        self.rodada()
        self.rodada()
        self.assertIn("ACHADOS", self.avisos()[0])
        self.assertTrue(self.uma.ler_livro())

    def fabrica(self, ligada="ligada", comentarios=(), etiquetas=(), **fora):
        repo = dict(full_name="x/home-repo", default_branch="main")
        head = dict(sha=self.pr["headRefOid"], repo=dict(full_name=fora.get("origem", "x/home-repo")))
        atual = dict(head=head, base=dict(ref=fora.get("base", "main"), repo=repo))
        atual |= dict(body="", draft=False, state="open", labels=[dict(name=n) for n in etiquetas])

        def gh(argumentos):
            if "actions/variables" in argumentos[0]:
                return json.dumps(dict(value=ligada))
            if "--jq" in argumentos:
                return "".join(json.dumps(texto) + "\n" for texto in comentarios)
            return json.dumps(atual)

        self.uma.chamar_gh = gh

    def test_1683_pr_que_a_fabrica_revisou_revisa_ou_vai_revisar_nao_abre(self):
        casos = (
            dict(),
            dict(ligada="desligada", etiquetas=("agent:review",)),
            dict(ligada="desligada", etiquetas=("agent:in-progress",)),
            dict(ligada="desligada", comentarios=("<!-- factory:reviewed %s -->" % ("a" * 40),)),
            dict(ligada="desligada", comentarios=("Revisor: agent-review (execução 9)",)),
        )
        for caso in casos:
            with self.subTest(caso):
                self.crew.write_text(self.auto.arquivo(), "{}")
                self.fabrica(**caso)
                self.rodada()
                self.assertFalse(self.abertos or self.uma.ler_livro())

    def test_fabrica_desligada_e_pr_sem_parecer_dela_abre(self):
        self.fabrica(ligada="desligada")
        self.rodada()
        self.assertEqual(1, len(self.abertos))

    def test_pr_para_outro_ramo_a_fabrica_nao_revisa_e_o_crew_abre(self):
        self.fabrica(base="outra")
        self.rodada()
        self.assertEqual(1, len(self.abertos))

    def test_pr_de_fork_a_fabrica_nao_revisa_e_o_crew_abre(self):
        self.fabrica(origem="y/home-repo")
        self.rodada()
        self.assertEqual(1, len(self.abertos))

    def test_autor_helium_abre_e_autor_neon_nao(self):
        meta = self.crew.file_state(self.crew.meta_path(self.autor["name"]))
        for modelo, abertos in (("agy/gemini-4-neon-medium", 0), ("agy/gemini-helium-medium", 1)):
            self.crew.write_text(self.crew.meta_path(self.autor["name"]), json.dumps(dict(meta, model=modelo)))
            self.rodada()
            self.assertEqual(len(self.abertos), abertos, modelo)

    def test_anterior(self):
        self.uma.revisoes_no_github = lambda *_: ["outro", "mais um"]
        self.rodada()
        self.assertFalse(self.abertos or self.avisos())

    def test_rascunho_e_freios_pulado_nao_abrem(self):
        self.pr["isDraft"] = True
        self.rodada()
        self.pr["isDraft"] = False
        self.pr["statusCheckRollup"][0]["conclusion"] = "SKIPPED"
        self.rodada()
        self.assertFalse(self.abertos or self.uma.ler_livro())

    def test_fix_avisa_mesmo_com_revisor_anterior_aberto(self):
        self.rodada()
        self.crew.write_text(self.abertos[0]["report"], "Veredito: ACHADOS")
        self.pr["headRefOid"] = "c" * 40
        self.rodada()
        self.rodada()
        self.assertEqual(len(self.abertos), 1)
        self.assertEqual([e["head"] for e in self.events() if e["kind"] == "pr_ready_review"], ["c" * 40])

    def test_trava_ocupada_deixa_para_proxima_passada(self):
        with open(self.auto.arquivo() + ".lock", "a+b") as trava:
            self.assertTrue(self.crew.module("crew_fila").tentar_travar(trava))
            self.rodada()
            self.assertFalse(self.abertos or self.uma.ler_livro())
        self.rodada()
        self.assertEqual(len(self.abertos), 1)

    def test_erro_ao_concluir_e_abrir_avisa_uma_vez_por_motivo(self):
        self.rodada()
        self.turno_com_agy_falso(self.abertos[0], "erro")
        self.crew.write_text(self.uma.caminho_do_livro(), "{corrupt")
        self.crew.write_text(os.environ["CREW_REPOS"], '{"home-repo": {}}')
        self.rodada()
        self.rodada()
        self.assertEqual(len([e for e in self.events() if e["kind"] == "revisao_auto"]), 2)
        self.assertEqual(self.crew.file_state(self.prs.arquivo())["t"], self.clock.time())

    def test_head_mudou(self):
        self.pr["headRefOid"] = "b" * 40
        self.rodada()
        self.rodada(180)
        self.assertFalse(self.abertos)
        self.rodada(120)
        self.assertEqual(len(self.abertos), 1)

    def test_folga_autor_e_chave(self):
        self.chave.unlink()
        self.rodada()
        self.chave.touch()
        self.rodada()
        recursos = self.crew.module("crew_recursos")
        recursos.ler_arquivo = lambda _: {"folga": False}
        self.rodada()
        recursos.ler_arquivo = lambda _: {"folga": True}
        self.crew.write_text(self.autor["state_file"], '{"state":"working"}')
        self.rodada()
        self.assertFalse(self.abertos or self.uma.ler_livro())
        self.crew.write_text(self.autor["state_file"], '{"state":"idle"}')
        self.rodada()
        self.assertEqual(len(self.abertos), 1)

    def test_autor_com_sessao_encerrada_no_meio_do_turno_nao_segura_a_revisao(self):
        self.crew.write_text(self.autor["state_file"], '{"state":"working"}')
        self.rodada()
        self.assertFalse(self.abertos)
        self.herdr.panes[self.autor["pane"]]["agent"] = None
        self.rodada()
        self.assertEqual(len(self.abertos), 1)

    def test_teto_sem_reservar_a_terceira(self):
        self.lista.extend(dict(self.pr, number=n) for n in (13, 14))
        for _ in range(3):
            self.rodada()
        self.assertEqual(len(self.abertos), 2)
        self.assertEqual(len(self.uma.ler_livro()), 2)
        self.turno_com_agy_falso(self.abertos[0], "Veredito: CLEAN")
        self.rodada()
        self.assertEqual(len(self.abertos), 3)

    def conferir_falha(self, motivo):
        self.rodada()
        self.rodada()
        self.assertFalse(self.uma.ler_livro())
        self.assertEqual(len(self.abertos), 1)
        self.assertEqual(len([e for e in self.events() if e["kind"] == "revisao_auto"]), 1)
        (aviso,) = self.avisos()
        self.assertIn(motivo, aviso)

    def test_sem_veredito(self):
        self.rodada()
        self.turno_com_agy_falso(self.abertos[0], "segredo do relatório")
        self.conferir_falha("resposta final sem veredito")
        self.assertNotIn("segredo", json.dumps(self.events()))

    def test_nao_abriu(self):
        def falhar(*args):
            self.subir(*args)
            raise self.crew.Fail("agent", "Neon indisponível")

        self.crew.module("crew_agy").subir = falhar
        self.rodada()
        self.conferir_falha("Neon indisponível")


RODAPE = "\n\nDocumento do worker preservado à parte, fora deste relatório:\n"
RASCUNHO = "segredo do rascunho\nVeredito: CLEAN"


class ProvaDoParecer(ComRevisor):
    def setUp(self):
        super().setUp()
        self.rodada()
        (self.meta,) = self.abertos
        self.pasta = os.path.dirname(self.meta["report"])

    def arquivo(self, nome):
        return os.path.join(self.pasta, nome)

    def gravar(self, nome, texto, depois=False):
        caminho = self.arquivo(nome)
        antes = os.stat(caminho).st_mtime if os.path.exists(caminho) else None
        self.crew.write_text(caminho, texto)
        if antes and not depois:
            os.utime(caminho, (antes, antes))

    def concluir(self):
        self.auto.concluir()
        return [e["resultado"] for e in self.events() if e["kind"] == "revisao_auto"]

    def falhou(self, motivo=""):
        (aviso,) = self.concluir()
        self.assertIn(motivo, aviso)
        self.assertTrue(aviso.startswith("sem veredito, reserva liberada"), aviso)
        self.assertNotIn("segredo", aviso)
        self.assertFalse(self.uma.ler_livro())
        self.rodada()
        self.assertEqual(len(self.abertos), 1)

    def aceitou(self, veredito):
        (aviso,) = self.concluir()
        self.assertTrue(aviso.startswith(veredito + " em "), aviso)
        self.assertTrue(self.uma.ler_livro())

    def estado(self, **campos):
        visto = self.crew.file_state(self.meta["state_file"])
        self.crew.write_text(self.meta["state_file"], json.dumps(dict(visto, **campos)))

    def tocar(self, nome):
        depois = os.path.getmtime(self.arquivo(nome)) + 3600
        os.utime(self.arquivo(nome), (depois, depois))

    def test_controles_clean_e_achados(self):
        self.turno_com_agy_falso(self.meta, "**Veredito: CLEAN**\r\nevidência")
        self.aceitou("CLEAN")

    def test_controle_achados_depois_de_erro_passageiro(self):
        self.turno_com_agy_falso(self.meta, "Veredito: ACHADOS")
        with open(self.arquivo("saida.jsonl"), encoding="utf-8") as f:
            ultima = f.read()
        velha = json.dumps(dict(event="result", result=dict(status="ERROR", response="x")))
        self.gravar("saida.jsonl", velha + "\n" + ultima)
        self.aceitou("ACHADOS")

    def test_rascunho_com_worker_ativo_espera(self):
        self.gravar("report.md", RASCUNHO)
        self.assertEqual(self.concluir(), [])
        self.assertTrue(self.uma.ler_livro())

    def test_encerrado_so_com_o_relatorio(self):
        self.gravar("report.md", RASCUNHO)
        self.estado(state="idle", turns=1, at="2999-01-01T00:00:00+00:00")
        self.falhou()

    def test_painel_fechado_com_turno_ativo(self):
        self.gravar("report.md", RASCUNHO)
        self.gravar("watch.json", '{"state": "gone"}')
        self.falhou()

    def test_turno_com_erro(self):
        self.turno_com_agy_falso(self.meta, RASCUNHO, status="ERROR")
        self.falhou()

    def test_resposta_vazia(self):
        self.turno_com_agy_falso(self.meta, " ")
        self.gravar("report.md", " ")
        self.falhou("turno encerrado sem prova de sucesso")

    def test_ultima_linha_que_nao_e_o_resultado(self):
        self.turno_com_agy_falso(self.meta, "Veredito: CLEAN")
        fim = dict(event="step", result=dict(status="SUCCESS", response="Veredito: CLEAN"))
        self.gravar("saida.jsonl", json.dumps(fim) + "\n")
        self.falhou()

    def test_sem_cota(self):
        self.turno_com_agy_falso(self.meta, "Veredito: CLEAN")
        cota = 'AGY_ERROR: {"short_error":"RESOURCE_EXHAUSTED (code 429)","error_code":429}'
        with open(self.arquivo("saida.jsonl"), encoding="utf-8") as f:
            antes = f.read()
        self.gravar("saida.jsonl", antes + cota + "\n")
        self.falhou()

    def test_rascunho_no_lugar_da_resposta_apos_falha_ao_preservar(self):
        self.turno_com_agy_falso(self.meta, "feito")
        self.gravar("report.md", RASCUNHO)
        self.falhou()

    def test_resultado_antigo_e_tentativa_interrompida(self):
        self.turno_com_agy_falso(self.meta, "Veredito: CLEAN")
        with open(self.arquivo("saida.jsonl"), encoding="utf-8") as f:
            antes = f.read()
        self.gravar("saida.jsonl", antes + '{"event":"step"}\n')
        self.falhou()

    def test_reinicio_sem_saida_nova(self):
        self.turno_com_agy_falso(self.meta, "Veredito: CLEAN")
        self.estado(state="working")
        self.assertEqual(self.concluir(), [])
        self.gravar("watch.json", '{"state": "gone"}')
        self.falhou()

    def test_idle_sem_turno(self):
        self.turno_com_agy_falso(self.meta, "Veredito: CLEAN")
        self.estado(turns=0)
        self.falhou()

    def test_relatorio_alterado_depois_do_fim(self):
        self.turno_com_agy_falso(self.meta, "Veredito: CLEAN")
        self.tocar("report.md")
        self.falhou()

    def test_saida_alterada_depois_do_fim(self):
        self.turno_com_agy_falso(self.meta, "Veredito: CLEAN")
        self.tocar("saida.jsonl")
        self.falhou()

    def test_reserva_mais_nova_que_o_turno(self):
        self.turno_com_agy_falso(self.meta, "Veredito: CLEAN")
        with self.uma.mudar_livro() as livro:
            livro["x/home-repo#12"]["at"] = "2999-01-01T00:00:00+00:00"
        (aviso,) = self.concluir()
        self.assertTrue(aviso.startswith("sem veredito"), aviso)

    def test_reserva_passou_para_outro_worker(self):
        self.turno_com_agy_falso(self.meta, "Veredito: CLEAN")
        with self.uma.mudar_livro() as livro:
            livro["x/home-repo#12"]["worker"] = "outro"
        (aviso,) = self.concluir()
        self.assertTrue(aviso.startswith("sem veredito"), aviso)
        self.assertEqual(self.uma.ler_livro()["x/home-repo#12"]["worker"], "outro")

    def com_rodape(self, *caminhos, corpo="Veredito: ACHADOS", resposta="Veredito: ACHADOS\n"):
        self.turno_com_agy_falso(self.meta, resposta)
        self.gravar("report.md", corpo + RODAPE + "".join(c + "\n" for c in caminhos))

    def test_rodape_do_crew_agy(self):
        self.com_rodape(self.arquivo("report-worker-1.md"), self.arquivo("report-worker-2.md"))
        self.aceitou("ACHADOS")

    def test_rodape_com_caminho_de_fora(self):
        self.com_rodape(os.path.join(self.state, "report-worker-1.md"))
        self.falhou()

    def test_rodape_com_texto_solto(self):
        self.com_rodape(self.arquivo("report-worker-1.md"), self.arquivo("Veredito: CLEAN"))
        self.falhou()

    def test_rodape_sobre_outro_corpo(self):
        self.com_rodape(self.arquivo("report-worker-1.md"), corpo="Veredito: CLEAN")
        self.falhou()

    def test_prefixo_arbitrario(self):
        self.turno_com_agy_falso(self.meta, "Veredito: ACHADOS")
        self.gravar("report.md", "Veredito: ACHADOS\n\nVeredito: CLEAN")
        self.falhou()

    def entregou(self):
        return self.uma.entregou_tudo(self.meta["name"])

    def test_rascunho_do_agy_nao_e_revisao_entregue(self):
        self.gravar("report.md", RASCUNHO)
        self.assertFalse(self.entregou())
        self.turno_com_agy_falso(self.meta, RASCUNHO, status="ERROR")
        self.assertFalse(self.entregou())
        self.assertEqual(self.uma.ler_livro()["x/home-repo#12"]["worker"], self.meta["name"])

    def test_turno_provado_do_agy_e_revisao_entregue(self):
        self.turno_com_agy_falso(self.meta, "Veredito: ACHADOS")
        self.assertTrue(self.entregou())

    def test_agy_parcial_provado_nao_e_entrega(self):
        self.turno_com_agy_falso(self.meta, "Resultado: parcial")
        self.assertFalse(self.entregou())

    def test_outros_provedores_seguem_pelo_relatorio(self):
        self.gravar("report.md", "Veredito: CLEAN")
        for modelo in ("claude-bridge/claude-opus-5-6", "openai-codex/gpt-6.3-astra"):
            self.crew.write_text(self.crew.meta_path(self.meta["name"]), json.dumps(dict(self.meta, model=modelo)))
            self.assertTrue(self.entregou(), modelo)

    def test_repo_renomeado_durante_a_revisao(self):
        self.turno_com_agy_falso(self.meta, "Veredito: CLEAN")
        repos = self.crew.load("repos.json")
        repos["home-repo"].update(nomes_antigos=["x/home-repo"], remote="https://github.com/x/novo")
        self.crew.write_text(os.environ["CREW_REPOS"], json.dumps(repos))
        self.aceitou("CLEAN")

    def test_rodape_sobre_a_resposta_cortada(self):
        self.com_rodape(self.arquivo("report-worker-1.md"), resposta="Veredito: ACHADOS\nressalva")
        self.falhou()

    def test_rodape_sem_quebra_final(self):
        self.com_rodape(self.arquivo("report-worker-1.md"))
        with open(self.meta["report"], encoding="utf-8") as f:
            inteiro = f.read()
        self.gravar("report.md", inteiro[:-1] + "X")
        self.falhou()

    def test_livro_quebrado_nao_barra_revisor_sem_entrega(self):
        self.crew.write_text(self.uma.caminho_do_livro(), "{corrupt")
        for modelo in ("claude-bridge/claude-opus-5-6", "openai-codex/gpt-6.3-astra", "agy/gemini-4-neon-medium"):
            self.crew.write_text(self.crew.meta_path(self.meta["name"]), json.dumps(dict(self.meta, model=modelo)))
            for texto in ("", "Resultado: parcial"):
                with self.subTest(modelo=modelo, texto=texto):
                    self.gravar("report.md", texto)
                    self.assertFalse(self.entregou())
