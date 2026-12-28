from unittest import mock

from scripts.posts_x.caminho import NaoPublicou
from scripts.posts_x.test_redes import ComRedes


class TestLinkedInBloqueado(ComRedes):
    def test_linkedin_bloqueado_mesmo_com_voto_e_rede_ligada(self):
        self.ligar("linkedin")
        self.por("linkedin")
        self.assertIn("LinkedIn bloqueado", " ".join(self.rodar()))
        self.assertFalse(self.mundo.subidas)
        self.assertFalse(self.no_ar("linkedin"))

    def test_linkedin_nao_sobe_nem_publica_midia_pronta(self):
        buffer = self.redes["linkedin"]
        conferir = mock.Mock()
        with mock.patch.object(buffer, "_canal") as canal, mock.patch.object(buffer, "_pedir") as pedir:
            canal.side_effect = AssertionError("tentou buscar o canal")
            with self.assertRaisesRegex(NaoPublicou, "LinkedIn bloqueado"):
                buffer.subir(None, self.raiz / "inexistente")
            with self.assertRaisesRegex(NaoPublicou, "LinkedIn bloqueado"):
                buffer.publicar({"partes": ["teste"], "midia": "pronta"}, conferir)
            canal.assert_not_called()
            pedir.assert_not_called()
            conferir.assert_not_called()


del ComRedes
