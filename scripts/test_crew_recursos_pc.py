import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from scripts.test_crew_empurrar import MaquinaEmpurra


class RecursosPC(MaquinaEmpurra):
    def setUp(self):
        super().setUp()
        self.local = Path(self.state, "_recursos-pc.json")
        self.remoto = Path(self.vps, "_maquinas/pc/recursos/_recursos-pc.json")
        self.agora = datetime.now(timezone.utc).replace(microsecond=0)
        self.dados = dict(
            at=self.hora(),
            host="pc",
            alcancavel=True,
            nucleos=8,
            memoria=dict(livre_mb=0, total_mb=8192),
            cpu=dict(uso_pct=0, fila=2),
            disco=dict(livre_gb=1.5, total_gb=128),
        )

    def hora(self, delta=0):
        return (self.agora + timedelta(seconds=delta)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def pacote(self, dados):
        self.local.write_text(json.dumps(dados))
        with (
            mock.patch.object(self.crew.module("crew_recursos"), "ler", side_effect=AssertionError),
            mock.patch.object(self.crew.module("crew_remote"), "ssh", side_effect=AssertionError),
        ):
            return self.empurrar.pacote({})

    def test_um_envio_sem_sondar_sem_textos_nem_alterar_o_retrato_da_fila(self):
        fila = Path(self.vps, "_recursos-pc.json")
        fila.write_text("original")
        dados = dict(
            self.dados,
            erro="privado",
            travas=["privado"],
            historico=["privado"],
            cpu=dict(self.dados["cpu"], processo="privado"),
        )
        pacote = self.pacote(dados)
        self.assertEqual(pacote["recursos_pc"], self.dados)
        self.assertNotIn("privado", json.dumps(pacote))
        self.assertTrue(self.enviar(pacote)["ok"])
        self.assertEqual(json.loads(self.remoto.read_text()), self.dados)
        self.assertEqual(self.remoto.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.remoto.parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual(fila.read_text(), "original")
        self.assertEqual(len(self.pacotes), 1)

    def test_ausente_mac_e_formato_invalido_nao_alteram_pacote(self):
        self.assertNotIn("recursos_pc", self.empurrar.pacote({}))
        for dados in (
            None,
            {},
            dict(self.dados, host="mac"),
            dict(self.dados, nucleos=True),
            dict(self.dados, at="texto"),
            dict(self.dados, at=self.hora(3600)),
        ):
            self.assertNotIn("recursos_pc", self.pacote(dados))
        self.lugar = "mac"
        self.assertNotIn("recursos_pc", self.pacote(self.dados))

    def test_receptor_revalida_sem_bloquear_o_cursor(self):
        pacote = self.pacote(self.dados)
        for campo, valor in [
            ("cpu", dict(uso_pct=101, fila=0)),
            ("cpu", dict(uso_pct=0, fila="privado")),
            ("memoria", dict(livre_mb=12, total_mb=10)),
            ("disco", dict(livre_gb=float("nan"), total_gb=1)),
            ("cpu", dict(uso_pct=0, fila=-1)),
        ]:
            adulterado = dict(self.dados, **{campo: valor})
            self.assertTrue(self.enviar(dict(pacote, recursos_pc=adulterado))["ok"])
            self.assertFalse(self.remoto.exists())
        self.assertTrue(self.enviar(dict(pacote, recursos_pc=dict(self.dados, erro="privado")))["ok"])
        self.assertEqual(json.loads(self.remoto.read_text()), self.dados)

    def test_falha_local_retomada_e_pacote_antigo(self):
        falha = dict(at=self.hora(-2), host="pc", alcancavel=False)
        self.enviar(self.pacote(dict(falha, erro="privado")))
        self.assertEqual(json.loads(self.remoto.read_text()), falha)
        self.enviar(self.pacote(self.dados))
        antes = self.remoto.stat().st_ino
        for pacote in (self.pacote(falha), self.pacote(self.dados), self.pacote({})):
            self.enviar(pacote)
        self.assertEqual(self.remoto.stat().st_ino, antes)
        self.assertEqual(json.loads(self.remoto.read_text()), self.dados)

    def test_sem_espaco_nao_impede_eventos(self):
        self.add_events([dict(kind="teste")])
        pacote = self.pacote(self.dados)
        with mock.patch("tempfile.NamedTemporaryFile", side_effect=OSError):
            resposta = self.enviar(pacote)
        self.assertEqual(resposta["cursor"], pacote["total"])
        self.assertFalse(self.remoto.exists())
