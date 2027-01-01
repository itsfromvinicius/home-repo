import datetime as dt
import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import Mock, patch

from scripts.fabrica import __main__ as cli
from scripts.fabrica import estado, medicao, passo, resgate
from scripts.fabrica import historico_paradas as historico
from scripts.fabrica.simulador import Simulador
from scripts.freios.instalar import Falha

DIA = "2026-12-27"
INICIO = medicao.instante(DIA)
FIM = INICIO + dt.timedelta(days=1)


def pr(n, ramo="agent/issue-1-2", hora="2026-12-27T23:59:59Z"):
    return dict(number=n, head=dict(ref=ramo), merged_at=hora, updated_at=hora)


def evento(segundo, nome=estado.BLOQUEIO, acao="labeled", ator="conta"):
    hora = (INICIO + dt.timedelta(seconds=segundo)).strftime(medicao.FORMATO)
    return dict(created_at=hora, event=acao, label=dict(name=nome), actor=dict(login=ator))


def commit(autor=resgate.BOT, committer=resgate.BOT):
    return dict(commit=dict(author=dict(name=autor), committer=dict(name=committer)))


class Resgate(unittest.TestCase):
    def setUp(self):
        self.rotas = {
            "": {"default_branch": "main"},
            "/pulls": [
                pr(1),
                pr(2),
                pr(3),
                pr(4),
                pr(5, "pi/x"),
                pr(6, hora="2026-12-28T00:00:00Z"),
            ],
            "/issues/1/events": [evento(86400)],
            "/issues/2/events": [
                evento(0),
                evento(10, acao="unlabeled", ator=historico.BOT),
            ],
            "/issues/2/comments": [
                dict(
                    body="A Fábrica parou aqui: conflito. Veja o log.",
                    author_association="OWNER",
                    created_at=DIA,
                )
            ],
            "/issues/3/events": [],
            "/issues/4/events": [],
            "/issues/5/events": [],
            "/issues/1272/events": [evento(1219), evento(1522, acao="unlabeled"), evento(1567)],
            "/issues/1272/comments": [],
            "/pulls/1/commits": [commit()],
            "/pulls/3/commits": [commit(committer="GitHub")],
            "/pulls/4/commits": [commit(), commit(autor="outro")],
        }

    def ler(self, caminho):
        prefixo = f"repos/{cli.DONO_DA_FABRICA}"
        self.assertTrue(caminho.startswith(prefixo))
        return self.rotas[caminho.removeprefix(prefixo).partition("?")[0]]

    def test_comando_so_le_e_exclui_fim_e_ramos_de_fora(self):
        with (
            patch.object(medicao, "ler_do_github", self.ler),
            redirect_stdout(io.StringIO()) as saida,
        ):
            self.assertEqual(cli.main(["resgate", "--desde", DIA, "--ate", "2026-12-28"]), 0)
        texto = saida.getvalue()
        self.assertIn("2026-12-27: 1 de 4 sem resgate (#1)", texto)
        self.assertIn("1 conflito", texto)
        self.assertIn("#2 2026-12-27T00:00:00Z: conflito | Fábrica", texto)

    def test_desbloqueio_em_ramo_pi_e_intervencao_fora_da_taxa(self):
        self.rotas["/pulls"] = [pr(1272, "pi/autonomia-pos-revisao", DIA + "T00:26:07Z")]
        medida = resgate.medir(cli.DONO_DA_FABRICA, INICIO, FIM, self.ler)
        self.assertEqual(medida["dias"], {})
        self.assertEqual(medida["paradas"], [])
        texto = resgate.texto(medida)
        self.assertIn("#1272", texto)
        self.assertIn("intervenção", texto)
        self.assertIn("agent:blocked retirada em 2026-12-27T00:25:22Z", texto)
        self.assertIn("desconhecido", texto)
        self.assertNotIn("sem resgate", texto)

    def test_parada_nunca_liberada_nao_conta_em_quem_destravou(self):
        presa = resgate.episodios(1, [evento(0)], [])
        solta = resgate.episodios(2, [evento(0), evento(1, acao="unlabeled", ator=historico.BOT)], [])
        texto = resgate.texto(dict(dias={}, paradas=presa + solta, outras=[]))
        quem = texto.partition("Quem destravou:\n")[2].partition("\n#")[0]
        self.assertEqual(quem, "  1 Fábrica")
        self.assertIn("  2 sem registro", texto)
        self.assertIn("#1 2026-12-27T00:00:00Z: sem registro | desconhecido", texto)

    def test_parada_liberada_por_autor_desconhecido_conta_em_quem_destravou(self):
        solta = resgate.episodios(1, [evento(0), evento(1, acao="unlabeled")], [])
        texto = resgate.texto(dict(dias={}, paradas=solta, outras=[]))
        quem = texto.partition("Quem destravou:\n")[2].partition("\n#")[0]
        self.assertEqual(quem, "  1 desconhecido")

    def test_simulador_recusa_comando_inesperado_e_historico_duplicado(self):
        api = Simulador("repo", {"pulls/2": dict(labels=[]), "issues/2/comments": []})
        api.gh("pr", "edit", "2", "--add-label", estado.BLOQUEIO)
        corpo = historico.da_fabrica("Parada", "a execução falhou")
        for args in (("close", "2"), ("comment", "2", "--body", "livre"), ("comment", "3", "--body", corpo)):
            with self.subTest(args=args), self.assertRaises(AssertionError):
                api.gh("pr", *args)
        api.gh("pr", "comment", "2", "--body", corpo)
        with self.assertRaises(AssertionError):
            api.gh("pr", "comment", "2", "--body", corpo)
        self.assertEqual([corpo], [c["body"] for c in api.todas("issues/2/comments")])
        self.assertEqual(len(api.efeitos), 2)

    def test_periodo_exige_as_duas_datas(self):
        for opcao in ("--desde", "--ate"):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as erro:
                cli.ler_argumentos(["resgate", opcao, DIA])
            self.assertEqual(erro.exception.code, 2)
        with self.assertRaises(Falha):
            resgate.medir("repo", FIM, INICIO, self.ler)

    def test_conta_apesar_de_ramos_intercalados_e_ignora_parada_na_mescla(self):
        self.rotas["/pulls"] = [pr(1), pr(5, "pi/teste"), pr(6, "outro"), pr(7)]
        self.rotas["/issues/1/events"] = [evento(86399)]
        self.rotas["/issues/7/events"] = [evento(1)]
        self.rotas["/issues/7/comments"] = []
        medida = resgate.medir(cli.DONO_DA_FABRICA, INICIO, FIM, self.ler)
        self.assertEqual(medida["dias"], {DIA: {"total": 2, "sem_resgate": [1]}})
        self.assertIn("PRs da Fábrica por dia de mescla (UTC):", resgate.texto(medida))
        self.assertEqual([p["pr"] for p in medida["paradas"]], [7])

    def test_fim_exclusivo_nao_corta_mescla_com_outro_fuso(self):
        self.rotas["/pulls"] = [pr(6, hora="2026-12-27T21:00:00-03:00"), pr(1)]
        medida = resgate.medir(cli.DONO_DA_FABRICA, INICIO, FIM, self.ler)
        self.assertEqual(medida["dias"], {DIA: {"total": 1, "sem_resgate": [1]}})

    def test_aviso_anterior_ou_posterior_so_nos_limites(self):
        for atraso in (-6, -5, 60, 61):
            hora = evento(atraso)["created_at"]
            aviso = dict(
                body=resgate.AVISO + "\n- Quem resolve: chief\n- Motivo: conflito",
                created_at=hora,
                author_association="MEMBER",
            )
            esperado = "conflito" if atraso in (-5, 60) else "sem registro"
            self.assertEqual(resgate.motivo_antigo(INICIO, [aviso]), esperado)

    def test_aviso_valido_depois_de_nao_confiavel_e_reescrito(self):
        aviso = dict(body=resgate.AVISO + "\n- Motivo: válido", created_at=DIA, author_association="OWNER")
        outro = dict(aviso, body=resgate.AVISO + "\n- Motivo: inválido")
        for atualizado in (evento(-1)["created_at"], evento(1)["created_at"]):
            notas = [dict(outro, author_association="NONE"), dict(outro, updated_at=atualizado), aviso]
            self.assertEqual(resgate.motivo_antigo(INICIO, notas), "válido")

    def test_motivos_de_mescla_manual(self):
        for motivo in ("caminho reservado", "a Porta pede", "risco é ALTA"):
            self.assertEqual(resgate.grupo(motivo), "caminho ou risco reservado à mescla manual")

    def test_lista_no_limite_de_commits_nao_prova_autonomia(self):
        for total in (249, 250, 251):
            paginas = iter([[commit()] * 100, [commit()] * 100, [commit()] * (total - 200)])
            ler = Mock(side_effect=paginas)
            if total == 249:
                self.assertTrue(resgate.so_da_fabrica(ler, "rota"))
            else:
                with self.assertRaisesRegex(Falha, "250"):
                    resgate.so_da_fabrica(ler, "rota")

    def test_recusa_intervalo_vazio(self):
        with self.assertRaises(Falha):
            resgate.medir("repo", FIM, FIM, self.ler)

    def test_troca_simultanea_nao_divide_e_registro_nao_se_repete(self):
        eventos = [
            evento(0),
            evento(4, acao="unlabeled"),
            evento(4, estado.PESSOA),
            evento(6, estado.PESSOA, "unlabeled"),
            evento(10),
            evento(13, acao="unlabeled"),
        ]
        registro = historico.Registro("Liberação", INICIO + dt.timedelta(seconds=13), "dono", "decisão tomada")
        comentario = dict(body=registro.texto(), author_association="OWNER")
        falso = dict(body=registro.texto(), author_association="NONE")
        automatico = registro._replace(papel="desconhecido")
        anterior = dict(body=automatico.texto(), user=dict(login=historico.BOT))
        achadas = resgate.episodios(2, eventos, [anterior, falso, comentario])
        self.assertEqual([p["quem"] for p in achadas], ["desconhecido", "dono"])

    def test_motivos_distintos_do_mesmo_grupo_e_aviso_reescrito(self):
        for arquivo in ("docs/guia.md", ".pi/regras.ts"):
            self.assertEqual(resgate.grupo(f"revisão é manual: {arquivo}"), "revisão é manual")
        comentario = self.rotas["/issues/2/comments"][0]
        comentario["updated_at"] = "2026-12-27T12:00:00Z"
        self.assertEqual(resgate.motivo_antigo(INICIO, [comentario]), "sem registro")

    def test_falha_do_historico_nao_impede_a_retomada(self):
        api = Mock()
        api.todas.side_effect = historico.ErroDoGitHub("sem rede")
        env = dict(PR="2", ACAO="unlabeled", LIGADA="true", ETIQUETA=estado.BLOQUEIO, HEAD_SHA="head")
        with patch.object(passo, "Cliente", return_value=api), patch.object(passo, "automatico") as agir:
            with self.assertLogs(level="WARNING"):
                passo.main(env)
            agir.assert_called_once_with(api, "2", "unlabeled", "head")

    def test_parar_e_liberar_so_anota_mudanca_real(self):
        gh = Mock()
        parada = dict(number=1, labels=[dict(name=estado.BLOQUEIO)])
        estado.na_pr(gh, dict(number=1, labels=[]), estado.BLOQUEIO, motivo="conflito")
        estado.na_pr(gh, parada, estado.BLOQUEIO)
        estado.reservar_conflito(gh, parada)
        avisos = [
            dict(body=c.args[-1], author_association="MEMBER") for c in gh.call_args_list if c.args[1] == "comment"
        ]
        abriu, fechou = map(historico.ler, avisos)
        self.assertEqual((abriu.acao, abriu.motivo, abriu.papel), ("Parada", "conflito", "Fábrica"))
        self.assertEqual((fechou.acao, fechou.motivo), ("Liberação", "atualizar o ramo em conflito"))

    def test_laco_recupera_mudancas_externas_sem_duplicar(self):
        eventos = [evento(0), evento(1, acao="unlabeled"), evento(2, "equipe:externa")]
        agora = dt.datetime.now(dt.timezone.utc).strftime(medicao.FORMATO)
        for item in eventos:
            item["created_at"] = agora
        api = Simulador("repo", {"issues/2/events": eventos, "issues/2/comments": []})
        env = dict(
            PR="2",
            ACAO="unlabeled",
            LIGADA="true",
            ETIQUETA=estado.BLOQUEIO,
            HEAD_SHA="head",
        )
        with (
            patch.object(passo, "Cliente", return_value=api),
            patch.object(passo, "automatico"),
        ):
            passo.main(env)
            passo.main(env)
        inicio, fim = map(historico.ler, api.todas("issues/2/comments"))
        self.assertEqual(inicio.acao, "Parada")
        self.assertEqual((fim.acao, fim.papel), ("Liberação", "agente"))
        self.assertEqual(fim.hora, medicao.instante(agora))
