import unittest
from datetime import datetime
from functools import cache
from itertools import permutations, product
from typing import NamedTuple
from unittest.mock import patch

from scripts.fabrica import passo
from scripts.fabrica.test_desbloqueio import Plataforma
from scripts.fabrica.test_passo import FUSAO, HEAD, RAMO, VELHO, registro, simulado
from scripts.fabrica.test_fluxos_dos_agentes import jobs


class Retomada(unittest.TestCase):
    def setUp(self):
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

    def test_reserva_esquecida_avisa_sem_liberar_nem_repetir(self):
        for nome in ("agent:in-progress", "agent:review", "agent:implement"):
            self.api.comentarios.clear()
            self.api.rotular(nome)
            self.api.eventos[-1]["created_at"] = "2026-01-01T10:00:00Z"
            passo.conferir_reserva(self.api, self.api.pr, datetime.fromisoformat("2026-01-01T11:29:59Z"))
            self.assertFalse(self.api.comentarios)
            passo.conferir_reserva(self.api, self.api.pr, datetime.fromisoformat("2026-01-01T11:30:00Z"))
            for _ in range(2):
                passo.main(dict(ACAO="agenda", PR=12, HEAD_SHA=HEAD, LIGADA="true"))
            self.assertEqual(len(self.api.comentarios), 1)
            self.assertIn(nome, self.api.comentarios[0]["body"])
            self.assertIn("Quem resolve: chief", self.api.comentarios[0]["body"])
        self.assertEqual(len(self.api.escritas), 3)
        self.gh.assert_not_called()

    def test_agenda_serializada_com_os_eventos(self):
        partes = jobs("promote-queued")[1]
        self.assertIn("github.event_name == 'schedule'", partes["listar"])
        for trecho in (".draft == false", ".labels == []", "agent:review", "agent:implement", "agent:in-progress"):
            self.assertIn(trecho, partes["listar"])
        self.assertIn("group: agent-loop-${{ matrix.pr.ramo }}", partes["retomar"])
        self.assertIn("ACAO: agenda", partes["retomar"])
        self.assertIn("python3 -m scripts.fabrica.passo", partes["retomar"])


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
            if not estado.trabalho and estado.armada != estado.head:
                estado = self.entregar(estado, "agenda", veto)
            if estado.clean == HEAD and not veto:
                self.assertEqual(estado.armada, HEAD, (ordem, perdas))
            elif estado.clean == HEAD:
                self.assertEqual(estado.aviso, HEAD, (ordem, perdas))
            else:
                self.assertEqual(estado.trabalho, "agent:review", (ordem, perdas))
                self.assertFalse(estado.armada)
