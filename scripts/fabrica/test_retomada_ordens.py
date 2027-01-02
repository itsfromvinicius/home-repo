import unittest
from functools import cache
from itertools import permutations, product
from typing import NamedTuple
from unittest.mock import patch

from scripts.fabrica import passo
from scripts.fabrica.test_desbloqueio import Plataforma
from scripts.fabrica.test_passo import (
    HEAD,
    RAMO,
    VELHO,
    registro,
)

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
