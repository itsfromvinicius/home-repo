import datetime as dt
import unittest
from http.client import IncompleteRead
from unittest.mock import Mock, call, patch

from scripts.fabrica import atualiza_pr, estado, paradas, resgate
from scripts.fabrica import historico_paradas as historico
from scripts.fabrica.simulador import Simulador
from scripts.fabrica.test_resgate import INICIO, evento
from scripts.freios.github_api import ErroDoGitHub

BLOQUEIO = estado.BLOQUEIO
PESSOA = estado.PESSOA


def registro(segundo, acao="Liberação", papel="dono"):
    hora = INICIO + dt.timedelta(seconds=segundo)
    corpo = historico.Registro(acao, hora, papel, "confirmado").texto()
    return dict(body=corpo, author_association="MEMBER")


class Atribuicao(unittest.TestCase):
    def test_somente_a_ultima_retirada_libera(self):
        eventos = [
            evento(0, acao="assigned"),
            evento(1),
            evento(2, PESSOA),
            evento(3, acao="unlabeled", ator=historico.BOT),
            evento(4, PESSOA, "renamed"),
            evento(5, PESSOA, "unlocked"),
            evento(6, PESSOA, "unlabeled", "z"),
            evento(7),
            evento(8, acao="unlabeled", ator=historico.BOT),
        ]
        primeira, segunda = resgate.episodios(1, eventos[::-1], [])
        self.assertEqual(primeira["inicio"], eventos[1]["created_at"])
        self.assertEqual(primeira["liberacao"], "needs-a-human retirada em 2026-12-27T00:00:06Z")
        self.assertEqual(primeira["quem"], "desconhecido")
        self.assertEqual(segunda["liberacao"], "agent:blocked retirada em 2026-12-27T00:00:08Z")
        self.assertEqual(segunda["quem"], "Fábrica")

    def test_equipe_exige_aplicacao_da_marca_exata_em_ate_um_minuto(self):
        for nome, acao, atraso, quem in (
            ("equipe:externa", "labeled", -60, "agente"),
            ("equipe:externa", "labeled", 60, "agente"),
            ("equipe:externa", "labeled", 61, "desconhecido"),
            ("equipe:externa", "labeled", 59, "agente"),
            ("equipe:externa", "unlabeled", 1, "desconhecido"),
            ("equipe:externa", "assigned", 1, "desconhecido"),
            ("equipe:exterior", "labeled", 1, "desconhecido"),
            ("equipe:outra", "labeled", 1, "desconhecido"),
        ):
            with self.subTest(nome=nome, acao=acao, atraso=atraso):
                eventos = [evento(0), evento(90, acao="unlabeled"), evento(90 + atraso, nome, acao)]
                (parada,) = resgate.episodios(1, eventos, [])
                self.assertEqual(parada["quem"], quem)

    def test_marca_inexata_nao_atribui_autoria(self):
        for marca in ("", "registro"):
            nota = registro(1)
            nota["body"] = nota["body"].replace(historico.MARCA, marca)
            self.assertIsNone(historico.ler(nota))

    def test_libera_com_declaracao_do_mesmo_tipo_e_prioriza_papel_conhecido(self):
        eventos = [evento(0), evento(4, acao="unlabeled")]
        for atraso, esperado in ((59, "dono"), (60, "dono"), (61, "desconhecido")):
            with self.subTest(atraso=atraso):
                notas = [registro(4, papel="desconhecido"), registro(4 + atraso)]
                (parada,) = resgate.episodios(1, eventos, notas)
                self.assertEqual(parada["quem"], esperado)
        notas = [registro(4, papel="desconhecido"), registro(4, papel="agente")]
        (parada,) = resgate.episodios(1, eventos, notas)
        self.assertEqual(parada["quem"], "agente")
        for nota, motivo, quem in (
            (registro(0), "sem registro", "dono"),
            (registro(4, "Parada"), "confirmado", "desconhecido"),
        ):
            (parada,) = resgate.episodios(1, eventos, [nota])
            self.assertEqual((parada["motivo"], parada["quem"]), (motivo, quem))

    def test_laco_desligado_ou_evento_alheio_nao_consulta_nem_escreve(self):
        for ligada, acao, etiqueta in (
            ("false", "labeled", BLOQUEIO),
            ("yes", "labeled", BLOQUEIO),
            ("true", "edited", BLOQUEIO),
            ("true", "unlabeled", "agent:review"),
        ):
            api = Mock()
            historico.completar(api, dict(LIGADA=ligada, ACAO=acao, ETIQUETA=etiqueta, PR="1"))
            self.assertEqual(api.mock_calls, [])

    def test_rede_que_cai_no_historico_nao_derruba_o_passo(self):
        env = dict(LIGADA="true", ACAO="unlabeled", ETIQUETA=BLOQUEIO, PR="1")
        for erro in (TimeoutError("lento"), ConnectionResetError(), IncompleteRead(b""), ErroDoGitHub("502")):
            with self.subTest(erro=erro), self.assertLogs(level="WARNING") as avisos:
                historico.completar(Mock(todas=Mock(side_effect=erro)), env)
                self.assertIn("Não conferi o histórico da PR #1", avisos.output[0])

    def test_completa_so_lacunas_das_ultimas_24h_sem_repetir(self):
        eventos = [evento(-1), evento(0, acao="unlabeled"), evento(100), evento(200, acao="unlabeled"), evento(300)]
        nota = dict(id=1, **registro(100, "Parada"))
        rota = "issues/1/comments"
        api = Simulador("repo", {"issues/1/events": eventos, rota: [nota]})
        with patch.object(historico, "dt", wraps=dt) as relogio:
            relogio.datetime.now.return_value = INICIO + dt.timedelta(days=1)
            relogio.timedelta = dt.timedelta
            for _ in range(2):
                historico.completar_recentes(api, "issues/1")
        original, primeira, segunda, terceira = api.todas(rota)
        self.assertEqual(original, nota)
        for item, indice, acao, verbo in (
            (primeira, 1, "Liberação", "retirada"),
            (segunda, 3, "Liberação", "retirada"),
            (terceira, 4, "Parada", "aplicada"),
        ):
            self.assertEqual(
                item["body"],
                f"{historico.MARCA}\n{acao} · {eventos[indice]['created_at']} · "
                f"desconhecido · etiqueta agent:blocked {verbo}; motivo não declarado",
            )


class Comandos(unittest.TestCase):
    def setUp(self):
        self.api = Simulador("repo", {"pulls/2": dict(labels=[]), "issues/2/comments": []})
        self.corpo = historico.da_fabrica("Parada", "a execução falhou")
        self.editar = ("pr", "edit", "2", "--add-label", BLOQUEIO)
        self.api.gh(*self.editar)

    def test_recusa_variacoes_sem_efeito(self):
        comando = ("pr", "comment", "2", "--body", self.corpo)
        for args in (
            comando[:-1],
            (*comando, "--edit-last"),
            ("issue", *comando[1:]),
            ("pr", "review", *comando[2:]),
            ("pr", "comment", "1", "--body", self.corpo),
            ("pr", "comment", "2", "--arquivo", self.corpo),
            ("pr", "comment", "2", "--body-file", self.corpo),
            (*comando[:-1], self.corpo + " · extra"),
            (*comando[:-1], self.corpo.replace("Parada", "Liberação")),
            (*comando[:-1], self.corpo.replace("Fábrica", "dono")),
            (*comando[:-1], self.corpo + " "),
            (*comando[:-1], self.corpo.replace(" · a execução", " ·  a execução")),
        ):
            with self.subTest(args=args), self.assertRaises(AssertionError):
                self.api.gh(*args)
        self.assertEqual(self.api.efeitos, [self.editar])
        self.assertEqual(self.api.todas("issues/2/comments"), [])

    def test_campos_extras_nao_passam_como_historico(self):
        with self.assertRaisesRegex(AssertionError, "fora do histórico"):
            self.api.gh("pr", "comment", "2", "--body", self.corpo + " · extra")
        self.assertEqual(self.api.efeitos, [self.editar])

    def test_aviso_nao_substitui_registro(self):
        with self.assertRaisesRegex(AssertionError, "aviso sem registro"):
            self.api.pedir("POST", "issues/2/comments", {"body": resgate.AVISO})
        self.assertEqual(self.api.todas("issues/2/comments"), [])

    def test_so_post_cria_comentario(self):
        for metodo in ("DELETE", "PUT"):
            with self.subTest(metodo=metodo), self.assertRaisesRegex(AssertionError, "não conhece"):
                self.api.pedir(metodo, "issues/2/comments", {"body": resgate.AVISO})
        self.assertEqual(self.api.todas("issues/2/comments"), [])

    def test_parada_nao_impede_aviso_em_outra_pr(self):
        for numero in ("1", "3"):
            with self.subTest(numero=numero):
                api = Simulador("repo", {"pulls/2": dict(labels=[]), f"issues/{numero}/comments": []})
                api.gh(*self.editar)
                rota = f"issues/{numero}/comments"
                api.pedir("POST", rota, {"body": resgate.AVISO})
                self.assertEqual(api.todas(rota)[0]["body"], resgate.AVISO)

    def test_troca_de_bloqueio_invalida_o_comentario_anterior(self):
        self.api.recursos["pulls/2"]["labels"] = [dict(name=PESSOA)]
        with self.assertRaises(AssertionError):
            self.api.gh("pr", "comment", "2", "--body", self.corpo)
        self.assertEqual(self.api.todas("issues/2/comments"), [])

    def test_recusa_segunda_parada_mesmo_apos_nova_edicao(self):
        self.api.gh("pr", "comment", "2", "--body", self.corpo)
        self.api.gh(*self.editar)
        with self.assertRaises(AssertionError):
            self.api.gh("pr", "comment", "2", "--body", self.corpo)
        self.assertEqual(len(self.api.todas("issues/2/comments")), 1)

    def test_etiqueta_retirada_entre_edicao_e_comentario(self):
        self.api.recursos["pulls/2"]["labels"].clear()
        with self.assertRaises(AssertionError):
            self.api.gh("pr", "comment", "2", "--body", self.corpo)
        self.assertEqual(self.api.todas("issues/2/comments"), [])


class Efeitos(unittest.TestCase):
    def test_parada_do_laco_registra_o_motivo_do_aviso(self):
        pr = dict(number=2, head=dict(sha="a"), labels=[])
        for etiqueta, motivo, registrado in (
            (BLOQUEIO, "falta uma trava neste head", "falta uma trava neste head"),
            (PESSOA, "qual dos dois?", "espera decisão"),
        ):
            cliente, exigir = Mock(), Mock()
            cliente.pedir.return_value = pr
            with (
                self.subTest(etiqueta=etiqueta),
                patch.object(paradas.porteiro, "no_laco", return_value=True),
                patch.object(paradas, "comentar"),
            ):
                paradas.parar(paradas.Alvo(cliente, 2, "a", exigir), motivo, etiqueta)
                self.assertTrue(exigir.call_args.args[4].endswith(" · Fábrica · " + registrado))

    def test_comando_registra_so_entrada_real_em_parada_de_pr(self):
        for tipo, atuais, novo, motivo in (
            ("pr", "agent:in-progress", BLOQUEIO, "a execução falhou"),
            ("pr", "outra", PESSOA, "espera decisão"),
            ("pr", BLOQUEIO, PESSOA, None),
            ("pr", PESSOA, BLOQUEIO, None),
            ("issue", "", BLOQUEIO, None),
        ):
            with self.subTest(tipo=tipo, atuais=atuais, novo=novo), patch.object(estado, "gh") as gh:
                gh.return_value = atuais
                estado.main(tipo, "2", novo)
                comentarios = [c.args for c in gh.call_args_list if c.args[1] == "comment"]
                if motivo:
                    (comando,) = comentarios
                    self.assertEqual(comando[:4], ("pr", "comment", "2", "--body"))
                    self.assertTrue(comando[4].endswith(" · Fábrica · " + motivo))
                else:
                    self.assertEqual(comentarios, [])

    def test_head_mudou_retira_atividade_sem_bloquear(self):
        with patch.object(estado, "gh", side_effect=[estado.ATIVA, "outra", ""]) as gh:
            estado.finalizar("2", "antiga")
        self.assertEqual(gh.call_args_list[-1], call("pr", "edit", "2", "--remove-label", estado.ATIVA))
        self.assertEqual(len(gh.call_args_list), 3)

    def test_conflito_nao_libera_se_resta_decisao_ou_nao_havia_bloqueio(self):
        for nomes in ([PESSOA, BLOQUEIO], [], [PESSOA]):
            gh = Mock()
            estado.reservar_conflito(gh, dict(number=2, labels=[dict(name=n) for n in nomes]))
            self.assertFalse(any(c.args[1] == "comment" for c in gh.call_args_list))

    def test_espera_decisao_nao_publica_falha_do_atualizador(self):
        pr = dict(number=2, state="open", labels=[dict(name=PESSOA)], head=dict(sha="h", repo=dict(full_name="r")))
        cliente = Mock(repositorio="r")
        cliente.pedir.return_value = pr
        with (
            patch.object(atualiza_pr, "Cliente", return_value=cliente),
            patch.object(atualiza_pr, "gh") as gh,
            patch.object(atualiza_pr.paradas, "comentar") as aviso,
        ):
            atualiza_pr.bloquear(2, "h", "base")
        aviso.assert_not_called()
        gh.assert_not_called()

    def test_motivo_da_pr_exige_palavra_chave(self):
        gh = Mock()
        pr = dict(number=2, labels=[])
        with self.assertRaises(TypeError):
            estado.na_pr(gh, pr, BLOQUEIO, "motivo")
        gh.assert_not_called()
