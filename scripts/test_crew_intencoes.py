import json
import os
import subprocess
import sys
import time
import unittest

from scripts.crew_intencoes import norma
from scripts.crew_pasta import pasta_temporaria

try:
    import fcntl
except ImportError:
    fcntl = None

CREW = os.path.join(os.path.dirname(os.path.abspath(__file__)), "crew.py")
GERAL = dict(CREW_CHEFE="chief")
LOJA = dict(CREW_PROJETO="loja")
SITE = dict(CREW_PROJETO="site")
BOTAO = "Troca o botão da loja"


class Caso(unittest.TestCase):
    def setUp(self):
        self.state = pasta_temporaria(self, "intencoes-")
        self.registro = os.path.join(self.state, "_chief", "intencoes.jsonl")

    def abrir(self, quem, *args):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CREW_", "TIME_"))}
        env.update(quem, CREW_STATE_DIR=self.state)
        return subprocess.Popen(
            [sys.executable, CREW, "intencoes", *map(str, args)],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
        )

    def fim(self, processo):
        saida, erro = processo.communicate(timeout=60)
        self.assertIn(processo.returncode, (0, 1), erro)
        return json.loads(saida)

    def rodar(self, quem, *args):
        feito = self.fim(self.abrir(quem, *args))
        self.assertTrue(feito["ok"], feito)
        return feito

    def recusa(self, quem, *args):
        feito = self.fim(self.abrir(quem, *args))
        self.assertFalse(feito["ok"], feito)
        return feito["error"]

    def propor(self, quem, fala, texto=BOTAO, *extra):
        projeto = () if quem != GERAL else ("--projeto", "loja")
        return self.rodar(quem, "propor", "--fala", fala, "--texto", texto, *projeto, *extra)

    def pedidos(self):
        return {p["id"]: p for p in self.rodar(GERAL, "listar")["pedidos"]}


class Ligado(Caso):
    def setUp(self):
        super().setUp()
        self.rodar(GERAL, "ligar")


class MesmoTexto(unittest.TestCase):
    def test_acento_caixa_pontuacao_e_espaco_nao_contam(self):
        self.assertEqual(norma("  Troca, o BOTÃO   da loja!"), norma(BOTAO.replace("ã", "a")))
        self.assertNotEqual(norma("Troca o botão"), norma("Troca o botão azul"))


class Desligado(Caso):
    def test_nasce_desligado_e_nada_grava(self):
        self.assertIn("desligado", self.recusa(LOJA, "propor", "--fala", "t-1", "--texto", BOTAO))
        self.assertFalse(os.path.exists(self.registro))

    def test_so_o_geral_liga_e_desliga(self):
        self.assertIn("geral", self.recusa(LOJA, "ligar"))
        self.rodar(GERAL, "ligar")
        self.assertIn("geral", self.recusa(LOJA, "desligar"))
        self.rodar(GERAL, "desligar")
        self.assertIn("desligado", self.recusa(LOJA, "propor", "--fala", "t-1", "--texto", BOTAO))


class UmTrabalho(Ligado):
    def test_mesma_fala_repetida_nao_cria_outro(self):
        a = self.propor(GERAL, "m-1")
        b = self.propor(LOJA, "m-1", "outras palavras")
        self.assertEqual((b["id"], b["como"], b["versao"]), (a["id"], "mesma fala", 1))
        self.assertEqual(len(self.pedidos()), 1)

    def test_mesma_fala_em_outro_projeto_e_recusada(self):
        self.propor(GERAL, "m-1")
        erro = self.recusa(SITE, "propor", "--fala", "m-1", "--texto", "outra coisa")
        self.assertNotIn(BOTAO, erro)
        self.assertEqual(len(self.pedidos()), 1)

    def test_mesmo_texto_no_projeto_aberto_junta_a_fala(self):
        a = self.propor(GERAL, "m-1")
        b = self.propor(LOJA, "t-1", "troca o botao da loja!")
        self.assertEqual((b["id"], b["como"], b["versao"]), (a["id"], "texto igual", 2))
        self.assertEqual([f["id"] for f in self.pedidos()["I1"]["falas"]], ["m-1", "t-1"])

    def test_mesmo_texto_em_outro_projeto_ou_depois_de_fechado_e_novo(self):
        self.propor(GERAL, "m-1")
        self.assertEqual(self.propor(SITE, "t-1")["id"], "I2")
        self.rodar(GERAL, "fechar", "I1", "--versao", 1, "--nota", "feito")
        self.assertEqual(self.propor(LOJA, "t-2")["id"], "I3")

    def test_grafia_do_projeto_nao_cria_outro(self):
        self.rodar(GERAL, "propor", "--projeto", " Loja", "--fala", "m-1", "--texto", BOTAO)
        for n, projeto in enumerate(("loja", "LOJA", "loja ")):
            feito = self.rodar(dict(CREW_PROJETO=projeto), "propor", "--fala", "t-%d" % n, "--texto", BOTAO)
            self.assertEqual((feito["id"], feito["como"]), ("I1", "texto igual"))
        self.assertEqual([p["projeto"] for p in self.pedidos().values()], ["loja"])

    def test_projeto_frente_e_repo_ficam_separados(self):
        self.propor(LOJA, "t-1", BOTAO, "--frente", "#939", "--repo", "home-repo")
        pedido = self.pedidos()["I1"]
        self.assertEqual((pedido["projeto"], pedido["frente"], pedido["repo"]), ("loja", "#939", "home-repo"))


class Julgamento(Ligado):
    def setUp(self):
        super().setUp()
        self.propor(GERAL, "m-1")

    def test_texto_diferente_nao_cria_ate_o_chief_dizer(self):
        resposta = self.propor(LOJA, "t-1", "O botão ficou feio")
        self.assertEqual((resposta["como"], resposta["candidatas"]), ("julgar", [dict(id="I1", texto=BOTAO, versao=1)]))
        self.assertEqual([len(p["falas"]) for p in self.pedidos().values()], [1])

    def test_so_o_juizo_nao_junta(self):
        antes = self.pedidos()
        self.assertEqual(self.propor(LOJA, "t-1", "Outro botão", "--juizo", "I1")["como"], "julgar")
        self.assertEqual(self.pedidos(), antes)

    def test_confirmacao_reencontra_historico(self):
        for v, escolha in enumerate(("azul", "verde"), 1):
            self.rodar(GERAL, "responder", "I1", "--versao", v, "--escolha", escolha, "--nota", "fosco")
        args = ("t-1", "Outro botão", "--juizo", "I1", "--confirmacao", "msg-7", "--versao", 3)
        volta = self.propor(LOJA, *args)
        historico = volta["respostas"]
        self.assertEqual([r["escolha"] for r in historico], ["azul", "verde"])
        self.assertEqual((historico[-1]["versao"], historico[-1]["nota"]), (3, "fosco"))
        self.assertEqual(self.propor(GERAL, *args)["respostas"], historico)
        self.assertEqual(self.pedidos()["I1"]["falas"][-1]["confirmacao"], "msg-7")

    def test_unir_exige_confirmacao_e_mesmo_projeto(self):
        self.propor(SITE, "s")
        self.propor(LOJA, "l", "Outro", "--juizo", "nova", "--vista", "I1")
        args = ("--versao", 1, "--em", "I1")
        self.assertIn("projeto", self.recusa(GERAL, "unir", "I2", *args, "--confirmacao", "sim"))
        self.assertIn("projeto", self.recusa(GERAL, "unir", "I1", "--versao", 1, "--em", "I2", "--confirmacao", "sim"))
        self.assertIn("confirma", self.recusa(GERAL, "unir", "I3", *args))
        self.assertEqual(len(self.pedidos()["I1"]["falas"]), 1)

    def test_pessoa_confirma_que_e_o_mesmo(self):
        resposta = self.propor(
            LOJA, "t-1", "O botão ficou feio", "--juizo", "I1", "--confirmacao", "sim", "--versao", 1
        )
        self.assertEqual((resposta["id"], resposta["versao"]), ("I1", 2))
        self.assertEqual(len(self.pedidos()), 1)

    def test_chief_diz_que_e_novo_vendo_todas_as_candidatas(self):
        velho = self.propor(LOJA, "t-1", "Rodapé novo", "--juizo", "nova")
        self.assertEqual(velho["como"], "julgar")
        novo = self.propor(LOJA, "t-1", "Rodapé novo", "--juizo", "nova", "--vista", "I1")
        self.assertEqual((novo["id"], novo["como"]), ("I2", "nova"))

    def test_juizo_sobre_pedido_que_nao_esta_aberto_no_projeto_e_recusado(self):
        self.rodar(GERAL, "fechar", "I1", "--versao", 1, "--nota", "feito")
        erro = self.recusa(LOJA, "propor", "--fala", "t-1", "--texto", "Botão feio", "--juizo", "I1")
        self.assertIn("I1", erro)
        self.assertEqual(len(self.pedidos()), 1)


class Versao(Ligado):
    def setUp(self):
        super().setUp()
        self.propor(GERAL, "m-1")

    def test_cada_alteracao_incrementa_e_versao_anterior_e_recusada(self):
        v2 = self.rodar(LOJA, "alterar", "I1", "--versao", 1, "--fala", "t-1", "--texto", "Botão azul")
        v3 = self.rodar(GERAL, "despachar", "I1", "--versao", 2, "--issue", 41)
        self.assertEqual((v2["versao"], v3["versao"]), (2, 3))
        for velha in (1, 2):
            self.assertIn("versão 3", self.recusa(GERAL, "fechar", "I1", "--versao", velha, "--nota", "x"))
        self.assertIn("versão 3", self.recusa(LOJA, "alterar", "I1", "--versao", 1, "--fala", "t-9", "--texto", "y"))
        self.assertEqual(self.rodar(GERAL, "fechar", "I1", "--versao", 3, "--nota", "ok")["versao"], 4)

    def test_um_trabalho_o_despacho_repetido_devolve_a_mesma_issue(self):
        self.rodar(GERAL, "despachar", "I1", "--versao", 1, "--issue", 41)
        repetido = self.rodar(GERAL, "despachar", "I1", "--versao", 2, "--issue", 41)
        self.assertEqual((repetido["issue"], repetido["versao"]), (41, 2))
        self.assertIn("#41", self.recusa(GERAL, "despachar", "I1", "--versao", 2, "--issue", 42))

    def test_uma_issue_nao_serve_a_dois_pedidos(self):
        self.propor(SITE, "t-1")
        self.rodar(GERAL, "despachar", "I1", "--versao", 1, "--issue", 41)
        self.assertIn("I1", self.recusa(GERAL, "despachar", "I2", "--versao", 1, "--issue", 41))

    def test_alteracao_repetida_nao_muda_nada(self):
        args = ("alterar", "I1", "--versao", 1, "--fala", "t-1", "--texto", "Botão azul")
        self.rodar(LOJA, *args)
        self.assertEqual(self.rodar(LOJA, *args)["versao"], 2)
        self.assertEqual(len(self.pedidos()["I1"]["falas"]), 2)

    def test_alterar_nao_duplica_texto_nem_reusa_fala(self):
        self.propor(LOJA, "t-1", "Rodapé", "--juizo", "nova", "--vista", "I1")
        self.assertIn("I1", self.recusa(LOJA, "alterar", "I2", "--versao", 1, "--fala", "t-2", "--texto", BOTAO))
        self.assertIn("I1", self.recusa(LOJA, "alterar", "I2", "--versao", 1, "--fala", "m-1", "--texto", "z"))


class Recibo(Ligado):
    def test_recibo_lista_todas_as_falas_inclusive_as_unidas(self):
        self.propor(GERAL, "m-1")
        self.propor(LOJA, "t-1")
        self.propor(LOJA, "t-2", "Muda o botão feio", "--juizo", "nova", "--vista", "I1")
        self.rodar(GERAL, "despachar", "I1", "--versao", 2, "--issue", 41)
        self.rodar(GERAL, "despachar", "I2", "--versao", 1, "--issue", 42)
        unido = self.rodar(GERAL, "unir", "I2", "--versao", 2, "--em", "I1", "--confirmacao", "msg")
        self.assertEqual((unido["issue"], unido["cancelar_issue"], unido["versao"]), (41, 42, 4))
        self.assertEqual(self.propor(LOJA, "t-2", "Muda o botão feio")["id"], "I1")
        recibo = self.rodar(GERAL, "fechar", "I1", "--versao", 4, "--nota", "no ar")["recibo"]
        self.assertEqual([f["id"] for f in recibo["falas"]], ["m-1", "t-1", "t-2"])
        self.assertEqual(recibo["falas"][2]["texto"], "Muda o botão feio")
        self.assertEqual(self.pedidos()["I1"]["recibo"], recibo)
        self.assertIn("feita", self.recusa(GERAL, "fechar", "I1", "--versao", 5, "--nota", "de novo"))

    def test_quem_fica_herda_a_unica_issue(self):
        self.propor(GERAL, "m-1")
        self.propor(LOJA, "t-1", "Rodapé", "--juizo", "nova", "--vista", "I1")
        self.rodar(GERAL, "despachar", "I2", "--versao", 1, "--issue", 42)
        unido = self.rodar(GERAL, "unir", "I2", "--versao", 2, "--em", "I1", "--confirmacao", "msg")
        self.assertEqual((unido["issue"], unido["cancelar_issue"]), (42, None))

    def test_pedido_nao_se_une_a_si_mesmo(self):
        self.propor(GERAL, "m-1")
        self.assertIn("outro", self.recusa(GERAL, "unir", "I1", "--versao", 1, "--em", "I1"))


class Autoridade(Ligado):
    def test_sem_identidade_a_entrada_e_recusada(self):
        for quem in ({}, dict(CREW_CHEFE="chief-pm"), dict(CREW_CHEFE="chief-fabrika")):
            with self.subTest(quem=quem):
                erro = self.recusa(quem, "propor", "--fala", "t-1", "--texto", BOTAO, "--projeto", "loja")
                self.assertIn("identidade", erro)
        self.assertEqual(self.pedidos(), {})

    def test_frente_de_um_repo_so_tem_a_identidade_dele_e_nao_vira_geral(self):
        fabrica = dict(CREW_CHEFE="chief-fabrica")
        self.rodar(fabrica, "propor", "--fala", "t-1", "--texto", BOTAO)
        self.assertEqual(self.pedidos()["I1"]["projeto"], "home-repo")
        for projeto in ("geral", "loja"):
            self.assertIn("identidade", self.recusa(dict(fabrica, CREW_PROJETO=projeto), "listar"))

    def test_projeto_chamado_geral_nao_vira_o_chief_geral(self):
        for projeto in ("geral", " Geral ", " "):
            with self.subTest(projeto=projeto):
                self.assertIn("identidade", self.recusa(dict(CREW_PROJETO=projeto), "desligar"))
        self.assertIn("--projeto", self.recusa(GERAL, "propor", "--projeto", "Geral", "--fala", "m-1", "--texto", "x"))
        self.assertTrue(self.rodar(GERAL, "listar")["ligado"])

    def test_frente_de_dois_repos_diz_qual_em_qualquer_grafia(self):
        for projeto in ("PerpetualMiner", "perpetualminer"):
            pm = dict(CREW_CHEFE="chief-pm", CREW_PROJETO=projeto)
            self.rodar(pm, "propor", "--projeto", "PerpetualMiner", "--fala", projeto, "--texto", BOTAO)
        self.assertEqual([len(p["falas"]) for p in self.pedidos().values()], [2])

    def test_entrada_so_mexe_no_proprio_projeto(self):
        self.propor(GERAL, "m-1")
        self.assertIn("loja", self.recusa(SITE, "propor", "--fala", "t-1", "--texto", "x", "--projeto", "loja"))
        self.assertIn("I1", self.recusa(SITE, "alterar", "I1", "--versao", 1, "--fala", "t-1", "--texto", "x"))
        self.assertEqual(self.rodar(SITE, "listar")["pedidos"], [])

    def test_so_o_geral_despacha_une_e_fecha(self):
        self.propor(GERAL, "m-1")
        self.propor(LOJA, "t-1", "Rodapé", "--juizo", "nova", "--vista", "I1")
        for args in (
            ("despachar", "I1", "--versao", 1, "--issue", 41),
            ("unir", "I2", "--versao", 1, "--em", "I1"),
            ("fechar", "I1", "--versao", 1, "--nota", "x"),
        ):
            with self.subTest(args=args[0]):
                self.assertIn("geral", self.recusa(LOJA, *args))

    def test_worker_nao_grava_e_geral_diz_o_projeto(self):
        worker = dict(GERAL, CREW_AGENT_NAME="home-x")
        self.assertIn("worker", self.recusa(worker, "propor", "--fala", "t-1", "--texto", "x", "--projeto", "loja"))
        self.assertIn("--projeto", self.recusa(GERAL, "propor", "--fala", "m-1", "--texto", "x"))
        self.assertIn("vazio", self.recusa(LOJA, "propor", "--fala", "t-1", "--texto", "?!"))

    def test_linha_ilegivel_recusa_em_vez_de_apagar(self):
        self.propor(GERAL, "m-1")
        with open(self.registro, "a", encoding="utf-8") as f:
            f.write('{"id": "I2"\n')
        self.assertIn("ilegível", self.recusa(LOJA, "propor", "--fala", "t-1", "--texto", "x"))
        with open(self.registro, encoding="utf-8") as f:
            self.assertEqual(len(f.readlines()), 2)


@unittest.skipUnless(fcntl, "a largada junta usa flock")
class VariosProcessos(Ligado):
    def juntos(self, comandos):
        with open(self.registro + ".lock", "a+b") as trava:
            fcntl.flock(trava, fcntl.LOCK_EX)
            processos = [self.abrir(quem, *args) for quem, args in comandos]
            time.sleep(2)
            self.assertEqual([p.poll() for p in processos], [None] * len(processos), "gravou sem a trava")
        return [self.fim(p) for p in processos]

    def test_oito_processos_um_pedido_e_nenhuma_fala_perdida(self):
        self.juntos([(LOJA, ("propor", "--fala", "t-%d" % n, "--texto", BOTAO)) for n in range(8)])
        (pedido,) = self.pedidos().values()
        self.assertEqual(sorted(f["id"] for f in pedido["falas"]), ["t-%d" % n for n in range(8)])
        self.assertEqual(pedido["versao"], 8)

    def test_oito_projetos_nenhum_pedido_perdido(self):
        self.juntos(
            [(dict(CREW_PROJETO="p%d" % n), ("propor", "--fala", "t-%d" % n, "--texto", BOTAO)) for n in range(8)]
        )
        self.assertEqual(sorted(self.pedidos()), ["I%d" % n for n in range(1, 9)])

    def test_alteracoes_juntas_so_uma_vence(self):
        self.propor(GERAL, "m-1")
        feitos = self.juntos(
            [
                (LOJA, ("alterar", "I1", "--versao", 1, "--fala", "t-%d" % n, "--texto", "texto %d" % n))
                for n in range(4)
            ]
        )
        self.assertEqual(sorted(f["ok"] for f in feitos), [False, False, False, True])
        self.assertEqual(self.pedidos()["I1"]["versao"], 2)


if __name__ == "__main__":
    unittest.main()
