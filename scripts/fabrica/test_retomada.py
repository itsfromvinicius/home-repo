import unittest
from copy import deepcopy
from datetime import datetime
from functools import cache
from itertools import permutations, product
from typing import NamedTuple
from unittest.mock import patch

from scripts.fabrica import passo
from scripts.fabrica.test_desbloqueio import Plataforma
from scripts.fabrica.test_passo import ACHADO, FUSAO, HEAD, RAMO, VELHO, registro, simulado
from scripts.fabrica.test_fluxos_dos_agentes import jobs


class Retomada(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("scripts.freios.achados.regra_desde", return_value="2025-01-01"))
        self.api = Plataforma()
        self.api.pr["labels"] = []
        self.gh = self.enterContext(patch.object(passo, "exigir"))
        self.enterContext(patch.object(passo, "Cliente", return_value=self.api))
        self.enterContext(patch.object(passo.entrada, "permissao_por_id", return_value="write"))

    def test_1198_registro_substitui_revisao_cancelada(self):
        github = simulado()
        github.recursos["issues/12/events"] = self.api.eventos
        rota = f"pulls?state=open&head=itsfromvinicius:{RAMO}&per_page=2"
        github.recursos[rota] = [github.recursos["pulls/12"]]
        with patch.object(passo, "Cliente", return_value=github), patch.object(passo, "exigir", github.gh):
            passo.main(dict(ACAO="unlabeled", ETIQUETA="agent:in-progress", PR=12, HEAD_SHA=HEAD, LIGADA="true"))
            passo.main(dict(BRANCH=RAMO, FLUXO="registro-da-pr.yml", CONCLUSAO="success", HEAD_SHA=HEAD))
        self.assertEqual(github.efeitos, [FUSAO])

    def test_1202_aviso_cancelado_com_duvida_nao_e_veto(self):
        parecer = self.api.revisoes[0]
        parecer["body"] = parecer["body"].replace("pessoa: não", "pessoa: dúvida")
        passo.main(dict(ACAO="agenda", PR=12, HEAD_SHA=HEAD, LIGADA="true"))
        self.gh.assert_called_once_with("pr", "merge", "12", "--auto", "--merge", "--match-head-commit", HEAD)

    def test_1185_veto_visivel(self):
        self.api.pr["body"] = "sem porta"
        passo.continuar(self.api, RAMO, "agent-review.yml")
        self.gh.assert_not_called()
        self.assertEqual(len(self.api.comentarios), 1)
        self.assertIn("Door", self.api.comentarios[0]["body"])
        self.assertIn("Quem resolve: chief", self.api.comentarios[0]["body"])

    def test_agenda_sem_autorizacao_avisa_sem_gastar(self):
        self.api.eventos.clear()
        for _ in range(2):
            passo.main(dict(ACAO="agenda", PR=12, HEAD_SHA=HEAD, LIGADA="true"))
        self.gh.assert_not_called()
        self.assertEqual(len(self.api.escritas), 1)
        self.assertIn("autorização", self.api.comentarios[0]["body"])

    def test_agenda_rele_rascunho_e_etiqueta(self):
        for mudanca in (dict(draft=True), dict(labels=[dict(name="outra")])):
            self.api.pr.update(draft=False, labels=[])
            self.api.pr.update(mudanca)
            passo.main(dict(ACAO="agenda", PR=12, HEAD_SHA=HEAD, LIGADA="true"))
        self.gh.assert_not_called()
        self.assertFalse(self.api.escritas)

    def agenda(self):
        passo.main(dict(ACAO="agenda", PR=12, HEAD_SHA=HEAD, LIGADA="true"))

    def test_reserva_esquecida_avisa_sem_liberar_nem_repetir(self):
        for nome, inicio, armada in product(RESERVAS, (True, False), (True, False)):
            with (
                self.subTest(nome=nome, inicio=inicio, armada=armada),
                patch.object(passo, "datetime", wraps=datetime) as relogio,
            ):
                self.conferir_aviso(nome, inicio, armada, relogio)

    def conferir_aviso(self, nome, inicio, armada, relogio):
        self.api.comentarios.clear()
        self.api.escritas.clear()
        self.api.revisoes.clear()
        self.api.rotular(nome)
        self.api.pr["auto_merge"] = armada
        self.gh.reset_mock()
        if inicio:
            self.api.eventos[-1]["created_at"] = "2026-01-01T10:00:00Z"
            relogio.now.return_value = datetime.fromisoformat("2026-01-01T11:29:59Z")
            self.agenda()
            self.assertFalse(self.api.comentarios)
        relogio.now.return_value = datetime.fromisoformat("2026-01-01T11:30:00Z")
        self.agenda()
        self.assertEqual(self.api.escritas, [("POST", "issues/12/comments")])
        self.assertIn(nome, self.api.comentarios[0]["body"])
        self.assertIn("Quem resolve: chief", self.api.comentarios[0]["body"])
        self.api.pr["auto_merge"] = False
        self.agenda()
        self.assertEqual(len(self.api.escritas), 1)
        if armada:
            self.assertTrue(self.gh.called)
            for chamada in self.gh.call_args_list:
                self.assertEqual(chamada.args, DESARMAR)
        else:
            self.gh.assert_not_called()

    def test_mudancas_durante_a_decisao(self):
        for antes, parecer, reserva, corpo in product(
            (True, False), ("", "FINDINGS", "dispensado"), ("", *RESERVAS), (True, False)
        ):
            with self.subTest(antes=antes, parecer=parecer, reserva=reserva, corpo=corpo):
                self.corrida(antes, parecer, reserva, corpo)

    def mudar(self, api, parecer, reserva, corpo):
        if parecer == "dispensado":
            api.revisoes[0]["state"] = "DISMISSED"
        elif parecer:
            novo = dict(registro(HEAD, achado=ACHADO), commit_id=HEAD, submitted_at="2027-01-02T00:00:00Z")
            api.revisoes.append(novo)
        if reserva:
            api.rotular(reserva)
        if corpo:
            api.pr["body"] = "Door: inválida"

    def corrida(self, antes, parecer, reserva, corpo):
        api = Plataforma()
        api.pr["labels"] = []
        pedir = api.pedir
        leituras = 0

        def ler(metodo, caminho, dados=None):
            nonlocal leituras
            if caminho == "pulls/12":
                leituras += 1
                if antes and leituras == 3:
                    self.mudar(api, parecer, reserva, corpo)
            return deepcopy(pedir(metodo, caminho, dados))

        def gravar(*args):
            if args == FUSAO:
                api.pr["auto_merge"] = True
                if not antes:
                    self.mudar(api, parecer, reserva, corpo)

        with (
            patch.object(passo, "Cliente", return_value=api),
            patch.object(api, "pedir", side_effect=ler),
            patch.object(passo, "exigir", side_effect=gravar) as gh,
        ):
            self.agenda()
        mudou = parecer or reserva or corpo
        esperado = [] if antes and mudou else [FUSAO]
        if not antes and mudou:
            esperado.append(DESARMAR)
        self.assertEqual([c.args for c in gh.call_args_list], esperado)

    def fechar_ao_armar(self, mesclada, sha):
        def fechar(*args):
            if args == FUSAO:
                self.api.pr.update(state="closed", merged=mesclada)
                self.api.pr["head"]["sha"] = sha

        self.gh.side_effect = fechar

    def test_1250_mescla_imediata_do_head_armado_nao_desarma(self):
        self.fechar_ao_armar(True, HEAD)
        self.agenda()
        self.gh.assert_called_once_with(*FUSAO)

    def test_1250_fechada_sem_mescla_ou_mesclada_em_outra_ponta_falha(self):
        for mesclada, sha in ((False, HEAD), (True, VELHO), (True, "c" * 40)):
            with self.subTest(mesclada=mesclada, sha=sha):
                self.api.pr.update(state="open", merged=False)
                self.api.pr["head"]["sha"] = HEAD
                self.gh.reset_mock()
                self.fechar_ao_armar(mesclada, sha)
                with self.assertRaises(SystemExit):
                    self.agenda()
                self.assertEqual([c.args for c in self.gh.call_args_list], [FUSAO, DESARMAR])

    def test_1250_erro_ao_reler_a_pr_nao_confirma_mescla(self):
        def falhar(*args):
            if args == FUSAO:
                self.api.pedir = unittest.mock.Mock(side_effect=OSError("sem PR"))

        self.gh.side_effect = falhar
        with self.assertRaisesRegex(OSError, "sem PR"):
            self.agenda()
        self.assertEqual([c.args for c in self.gh.call_args_list], [FUSAO, DESARMAR])

    def test_falha_ao_confirmar_depois_de_armar_desarma(self):
        def falhar(caminho):
            raise OSError("sem resposta")

        def gravar(*args):
            if args == FUSAO:
                self.api.todas = falhar

        self.gh.side_effect = gravar
        with self.assertRaisesRegex(OSError, "sem resposta"):
            self.agenda()
        self.assertEqual([c.args for c in self.gh.call_args_list], [FUSAO, DESARMAR])

    def test_teto_nao_solte_reserva_nova(self):
        self.api.revisoes.clear()
        self.api.revisado = VELHO
        self.api.execucoes["agent-review.yml"] = ["success"] * 2
        pedir = self.api.pedir
        for nome in RESERVAS:
            self.api.eventos = self.api.eventos[:1]
            self.api.pr["labels"] = []
            leituras = 0

            def ler(metodo, caminho, dados=None, nome=nome):
                nonlocal leituras
                if caminho == "pulls/12":
                    leituras += 1
                    if leituras == 4:
                        self.api.rotular(nome)
                return deepcopy(pedir(metodo, caminho, dados))

            with patch.object(self.api, "pedir", side_effect=ler):
                self.agenda()
            self.assertEqual(leituras, 4)
            self.gh.assert_not_called()
            self.assertFalse(self.api.escritas)

    def test_reserva_expirada_com_eventos_posteriores_nao_perde_aviso(self):
        self.api.rotular("agent:review")
        self.api.eventos[-1]["created_at"] = "2026-01-01T10:00:00Z"
        for evento in ("unlabeled", "assigned"):
            self.api.eventos.append(
                dict(event=evento, label=dict(name="agent:review"), created_at="2026-01-01T11:30:00Z")
            )
        with patch.object(passo, "datetime", wraps=datetime) as relogio:
            relogio.now.return_value = datetime.fromisoformat("2026-01-01T11:31:00Z")
            self.agenda()
        self.assertEqual(self.api.escritas, [("POST", "issues/12/comments")])
        self.gh.assert_not_called()

    def test_reserva_sem_inicio_nao_herda_a_data_da_reserva_anterior(self):
        self.api.rotular("agent:review")
        self.api.eventos[-1]["created_at"] = "2026-01-01T11:00:00Z"
        self.api.rotular("agent:review")
        with patch.object(passo, "datetime", wraps=datetime) as relogio:
            relogio.now.return_value = datetime.fromisoformat("2026-01-01T11:30:00Z")
            self.agenda()
        self.assertEqual(self.api.escritas, [("POST", "issues/12/comments")])

    def test_aviso_nao_migra_para_outra_reserva_ou_head(self):
        self.api.rotular("agent:review")
        reserva = self.api.pr["labels"]
        casos = ((VELHO, reserva), ("c" * 40, reserva), (HEAD, []), (HEAD, reserva + [dict(name="produto")]))
        for head, etiquetas in casos:
            atual = deepcopy(self.api.pr)
            atual["head"]["sha"] = head
            atual["labels"] = etiquetas
            with (
                patch.object(self.api, "pedir", side_effect=[self.api.pr, self.api.pr, atual]),
                patch.object(passo.paradas, "comentar") as comentar,
            ):
                self.agenda()
                self.assertEqual(self.api.pedir.call_count, 3)
                comentar.assert_not_called()
        self.gh.assert_not_called()

    def test_agenda_ignora_rascunho_antes_de_desarmar(self):
        self.api.pr.update(draft=True, auto_merge=True)
        self.agenda()
        self.gh.assert_not_called()

    def test_desarmar_ao_mudar_so_a_mescla_no_mesmo_head(self):
        for pedido, head in product(("mesclar", "agent:review"), (VELHO, HEAD, "c" * 40)):
            with self.subTest(pedido=pedido, head=head):
                self.gh.reset_mock()
                pr = deepcopy(self.api.pr)
                pr["head"]["sha"] = HEAD
                self.api.pr["head"]["sha"] = head
                self.api.pr.update(auto_merge=True, labels=[dict(name="agent:review")])
                pr["labels"] = []
                passo.publicar(self.api, pr, pedido, dict(head=HEAD, corpo=pr["body"]))
                esperado = [DESARMAR] if pedido == "mesclar" and head == HEAD else []
                self.assertEqual([c.args for c in self.gh.call_args_list], esperado)

    def test_confirmacao_depois_do_comando_rejeita_troca_de_head_base_corpo_ou_etiqueta(self):
        for troca in (dict(sha=VELHO), dict(sha="c" * 40), dict(draft=True), dict(body=""), dict(labels=[])):
            with self.subTest(troca=troca):
                self.confirmar(troca)

    def confirmar(self, troca):
        pr = self.api.pr
        original = deepcopy(pr)
        pr["labels"] = [dict(name="produto")]

        def armar(*args):
            if args == FUSAO:
                pr["auto_merge"] = True
                if "sha" in troca:
                    pr["head"].update(troca)
                else:
                    pr.update(troca)

        self.gh.reset_mock()
        self.gh.side_effect = armar
        passo.main(dict(ACAO="edited", PR=12, HEAD_SHA=HEAD, LIGADA="true"))
        self.assertEqual([c.args for c in self.gh.call_args_list], [FUSAO, DESARMAR])
        self.api.pr = original

    def test_merge_puro_nao_esconde_parecer_atual(self):
        for achado in ("", ACHADO):
            self.api.revisoes = [
                dict(registro(VELHO), commit_id=VELHO),
                dict(registro(HEAD, achado=achado), commit_id=HEAD),
            ]
            self.gh.reset_mock()
            with patch.object(passo, "merge_puro", return_value=True):
                self.agenda()
            esperado = ("pr", "edit", "12", "--add-label", "agent:implement") if achado else FUSAO
            self.gh.assert_called_once_with(*esperado)

    def test_retirada_de_parada_tambem_preserva_merge_puro_do_pai_limpo(self):
        self.api.revisoes = [dict(registro(VELHO), commit_id=VELHO)]
        with patch.object(passo, "merge_puro", return_value=True) as puro:
            passo.main(dict(ACAO="unlabeled", ETIQUETA="agent:blocked", PR=12, HEAD_SHA=HEAD, LIGADA="true"))
        puro.assert_called_once_with(self.api.pr, VELHO)
        self.gh.assert_not_called()

    def test_parecer_anterior_sem_clean_nao_poupa_revisao(self):
        self.api.revisoes = [dict(registro(VELHO, achado=ACHADO), commit_id=VELHO)]
        with patch.object(passo, "merge_puro", return_value=True) as puro:
            self.agenda()
        puro.assert_not_called()
        self.gh.assert_called_once_with("pr", "edit", "12", "--add-label", "agent:review")

    def test_retirada_de_trabalho_sem_autorizacao_nao_arma(self):
        self.api.eventos.clear()
        passo.main(dict(ACAO="unlabeled", ETIQUETA="agent:review", PR=12, HEAD_SHA=HEAD, LIGADA="true"))
        self.gh.assert_not_called()
        self.assertEqual(self.api.escritas, [("POST", "issues/12/comments")])

    def test_cancelamento_nao_e_falha_do_agente(self):
        passo.main(dict(BRANCH=RAMO, FLUXO="agent-review.yml", CONCLUSAO="cancelled", HEAD_SHA=HEAD))
        self.gh.assert_called_once_with(*FUSAO)

    def test_agenda_serializada_com_os_eventos(self):
        partes = jobs("promote-queued")[1]
        self.assertIn("github.event_name == 'schedule'", partes["listar"])
        for trecho in (".draft == false", ".labels == []", "agent:review", "agent:implement", "agent:in-progress"):
            self.assertIn(trecho, partes["listar"])
        self.assertIn("group: agent-loop-${{ matrix.pr.ramo }}", partes["retomar"])
        self.assertIn("ACAO: agenda", partes["retomar"])
        self.assertIn("python3 -m scripts.fabrica.passo", partes["retomar"])


RESERVAS = ("agent:in-progress", "agent:review", "agent:implement")
DESARMAR = ("pr", "merge", "12", "--disable-auto")
EVENTOS = ("agent-review.yml", "freios.yml", "registro-da-pr.yml", "unlabeled", "synchronize")


class Estado(NamedTuple):
    head: str = VELHO
    clean: str = ""
    trabalho: str = "agent:in-progress"
    armada: str = ""
    aviso: str = ""
    verdes: frozenset = frozenset()

    def ocorrer(self, evento):
        if evento == "synchronize":
            return self._replace(head=HEAD, verdes=frozenset())
        if evento == "agent-review.yml":
            return self._replace(clean=self.head, trabalho="" if self.trabalho == "agent:review" else self.trabalho)
        if evento == "unlabeled":
            return self._replace(trabalho="" if self.trabalho == "agent:in-progress" else self.trabalho)
        return self._replace(verdes=self.verdes | {evento})


class Ordens(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("scripts.freios.achados.regra_desde", return_value="2025-01-01"))
        self.enterContext(patch.object(passo.entrada, "permissao_por_id", return_value="write"))
        self.enterContext(patch.object(passo, "merge_puro", return_value=False))
        self.entregar = cache(self.entregar)
        self.addCleanup(self.entregar.cache_clear)

    def entregar(self, estado, evento, veto):
        api = Plataforma()
        api.pr["head"]["sha"] = estado.head
        api.pr["auto_merge"] = bool(estado.armada)
        api.pr["labels"] = [dict(name=estado.trabalho)] if estado.trabalho else []
        api.revisado = VELHO
        api.revisoes = [dict(registro(estado.clean), commit_id=estado.clean)] if estado.clean else []
        if veto:
            api.pr["body"] = "Door: inválida"
        for indice, fluxo in ((0, "freios.yml"), (2, "registro-da-pr.yml")):
            if fluxo not in estado.verdes:
                api.checks[indice]["status"] = "in_progress"
        env = dict(PR=12, HEAD_SHA=estado.head, LIGADA="true", ETIQUETA="agent:in-progress")
        if evento.endswith(".yml"):
            env.update(BRANCH=RAMO, FLUXO=evento, CONCLUSAO="success")
        else:
            env.update(ACAO=evento, ANTES=VELHO, ATOR="dono", ATOR_ID="1")
        with patch.object(passo, "Cliente", return_value=api), patch.object(passo, "exigir") as gh:
            passo.main(env)
        for chamada in gh.call_args_list:
            estado = self.efeito(estado, chamada.args, veto)
        if api.comentarios:
            texto = api.comentarios[-1]["body"]
            self.assertIn("Motivo:", texto)
            self.assertIn("Quem resolve: chief", texto)
            estado = estado._replace(aviso=estado.head)
        return estado

    def efeito(self, estado, args, veto):
        if "--auto" in args:
            self.assertFalse(veto)
            self.assertEqual(estado.clean, estado.head)
            self.assertEqual(args[-2:], ("--match-head-commit", estado.head))
            return estado._replace(armada=estado.head)
        if "--disable-auto" in args:
            return estado._replace(armada="")
        self.assertEqual(args[-1], "agent:review")
        self.assertNotEqual(estado.head, VELHO)
        self.assertNotEqual(estado.clean, estado.head)
        return estado._replace(trabalho=args[-1])

    def test_ordens_e_perdas(self):
        for ordem, perdas, veto in product(permutations(EVENTOS), product((False, True), repeat=5), (False, True)):
            estado = Estado()
            for evento, perdido in zip(ordem, perdas):
                estado = estado.ocorrer(evento)
                if not perdido:
                    estado = self.entregar(estado, evento, veto)
            estado = self.entregar(estado, "agenda", veto)
            if estado.clean == HEAD and not veto:
                completos = {"freios.yml", "registro-da-pr.yml"} <= estado.verdes
                self.assertEqual(estado.armada, HEAD if completos else "", (ordem, perdas))
            elif estado.clean == HEAD:
                self.assertEqual(estado.aviso, HEAD, (ordem, perdas))
            else:
                self.assertEqual(estado.trabalho, "agent:review", (ordem, perdas))
                self.assertFalse(estado.armada)
