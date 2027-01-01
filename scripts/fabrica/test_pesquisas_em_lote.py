import json
import os
import unittest
from unittest.mock import patch

from scripts.fabrica import entrada, estado, etapa, passo_do_mapa as passo
from scripts.fabrica.test_etapa import BASE, GitHub
from scripts.fabrica.test_passo_do_mapa import REPO, GitHub as Mapa


class DuasPesquisasNoMesmoMapa(unittest.TestCase):
    def test_lote_com_duas_pesquisas_registra_e_fecha_as_duas(self):
        api, git = Mapa(), GitHub()
        pai = api.mapa()
        for n in (2, 3):
            api.filha(n)["labels"].append({"name": estado.ATIVA})
        lidas = [{"number": n, "mapa": {"number": 1, "body": pai["body"]}} for n in (2, 3)]

        def publicar(rota, **dados):
            if not rota.endswith("/comments"):
                return git(rota, **dados)
            n = int(rota.split("/")[1])
            comentario = dict(id=80 + n, user={"id": 7}, body=dados["body"])
            api.recursos[rota].append(comentario)
            api.recursos[f"issues/{n}"]["comments"] += 1
            return comentario

        ambiente = dict(
            GITHUB_ACTIONS="true",
            GITHUB_JOB="apply",
            GITHUB_REPOSITORY=REPO,
            ETAPA="agent:research",
            VERSOES=json.dumps(entrada.versoes_do_lote(lidas)),
        )
        with (
            patch.dict(os.environ, ambiente),
            patch.object(passo, "Cliente", return_value=api),
            patch.object(entrada, "livre", return_value=True),
            patch.object(etapa, "api", publicar),
        ):
            for n in (2, 3):
                material = {"texto": "Nota.", "learning": {"kind": "none"}}
                item = dict(number=n, tag="step", route="requested-step", kind="research")
                etapa.publicar(dict(item, comment=f"Achado {n}.", material=material), REPO, BASE)
        self.assertEqual([api.recursos[f"issues/{n}"]["state"] for n in (2, 3)], ["closed", "closed"])
