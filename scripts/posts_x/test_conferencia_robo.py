import json

from scripts.posts_x import conferencia_robo, fila, marcas_do_robo, revisar, vps_partes
from scripts.posts_x.test_caminhos_e_checks import DoApp
from scripts.posts_x.test_conferencia_ideia import EXTREMOS


class AntesDeEnviar(DoApp):
    def setUp(self):
        super().setUp()
        self.partes = vps_partes.ler(self.pasta, "a")
        self.ficha = {
            "fase": "chamando",
            "selo_robo": vps_partes.selo(self.partes),
            "selo": self.dados()["selo"],
            "barra": revisar.SEM_NOTAS,
        }

    def motivo(self, **fichas):
        (self.pasta / marcas_do_robo.ESTADO).write_text(json.dumps(fichas))
        return conferencia_robo.impedimento(self.pasta, "a", self.partes)

    def test_outro_post_em_duvida_ou_em_envio_bloqueia_ate_resolver(self):
        self.assertIn("dúvida", self.motivo(a=self.ficha, b={"fase": "duvida"}))
        for estado in ("enviando", "duvida", "publicado"):
            outro = {"id": "b", "quando": self.hora.isoformat(), "estado": estado}
            fila.gravar({"posts": [outro]}, self.pasta)
            if estado == "publicado":
                self.assertEqual(self.motivo(a=self.ficha), "")
            else:
                self.assertIn("dúvida", self.motivo(a=self.ficha))

    def test_so_a_chamada_desta_montagem_pode_clicar(self):
        self.assertEqual(self.motivo(a=self.ficha), "")
        for fase in ("aguardando", "esperando", "saiu"):
            self.assertIn("reserva", self.motivo(a=self.ficha | {"fase": fase}))
        for selo in ("0" * 16, "f" * 16):
            self.assertIn("reserva", self.motivo(a=self.ficha | {"selo_robo": selo}))
        del self.ficha["selo_robo"]
        self.assertIn("reserva", self.motivo(a=self.ficha))

    def test_o_selo_das_notas_nao_aceita_aproximacao(self):
        for selo in EXTREMOS:
            self.assertIn("barra", self.motivo(a=self.ficha | {"barra": selo}))
        self.assertEqual(self.motivo(a=self.ficha), "")

    def test_sem_ficha_so_o_cartao_antigo_limpo_e_aprovado_passa(self):
        dados = revisar.ler(self.pasta)
        limpo = dados["posts"][0]
        self.assertEqual(self.motivo(), "")
        mudancas = (
            {"ideia_id": "i"},
            {"revogacao": 1},
            {"comentarios": [{"alvo": "texto", "versao": 1, "comentario": "Wait"}]},
            {"estado": "para revisar"},
            {"estado": "aguardando"},
        )
        for mudanca in mudancas:
            dados["posts"][0] = limpo | mudanca
            revisar.gravar(self.pasta, dados)
            self.assertIn("sem a aprovação", self.motivo(), mudanca)
