import unittest
from unittest.mock import Mock, patch

from scripts.fabrica import cartografia, ponte_rodada, rodada
from scripts.fabrica.entrega import Recusa


def comentario(i, body, autor=1):
    return {"id": i, "body": body, "user": {"id": autor, "type": "User"}}


def proposta():
    return dict(
        fase="grilling",
        decisoes=[],
        depois=["Prazo"],
        perguntas=[["Vale por envio?", "Sim"]],
        linguagem=["Pedido", "Envio", "Dois pacotes", "Um extraviado"],
    )


def plano():
    return dict(
        titulo="Entrega",
        destino="Escolher prazo",
        notas="Loja",
        neblina="Frete",
        fora="Estoque",
        filhos=[
            dict(tipo="research", titulo="Prazo", pergunta="Quantos dias?", depende=[]),
            dict(tipo="grilling", titulo="Limite", pergunta="Aceita?", depende=[1]),
        ],
    )


class Git:
    def __init__(self):
        self.issues = []
        self.relacoes = {}

    def todas(self, rota):
        return self.relacoes.setdefault(rota, [])

    def pedir(self, metodo, rota, dados=None):
        if rota.startswith("issues?"):
            return self.issues
        if rota == "issues":
            n = len(self.issues) + 1
            item = dict(dados, number=n, id=100 + n, user={"id": 1}, html_url=f"https://example.org/{n}")
            self.issues.append(item)
            if n == 2:
                raise TimeoutError
            return item
        self.relacoes.setdefault(rota, []).append({"id": next(iter(dados.values()))})


class Rodada(unittest.TestCase):
    def setUp(self):
        self.texto = rodada.montar("grilling", 1, proposta(), None)
        self.lista = [comentario(10, self.texto)]

    def ler(self):
        return rodada.ler(self.lista, 1, lambda u: u["id"] == 1)

    def test_robo_invasor_e_resposta_dupla(self):
        self.lista.extend(
            [
                comentario(11, "Rodada 1: sim", 2),
                comentario(12, "<!-- factory -->\nRodada 1: sim"),
                comentario(13, self.texto, 2),
                comentario(14, "Rodada 2: sim"),
            ]
        )
        self.assertIsNone(self.ler().resposta)
        self.lista.extend([comentario(15, "Rodada 1: não"), comentario(16, "Rodada 1: sim")])
        self.assertEqual(self.ler().resposta, "não")
        self.assertFalse(self.ler().confirmada)

    def test_final_exige_sim_posterior(self):
        self.lista.append(comentario(11, "Rodada 1: sim"))
        self.assertFalse(self.ler().confirmada)
        fim = dict(fase="final", decisoes=["Por envio"], depois=[], perguntas=[])
        self.lista.append(comentario(12, rodada.montar("grilling", 2, fim, self.ler())))
        self.lista.append(comentario(13, "Rodada 1: sim"))
        self.assertIsNone(self.ler().resposta)
        for resposta in ("não", "sim, mas com ajustes"):
            with self.subTest(resposta=resposta):
                atual = rodada.ler([*self.lista, comentario(14, "Rodada 2: " + resposta)], 1, lambda _: True)
                self.assertFalse(atual.confirmada)
        self.lista.append(comentario(14, "Rodada 2: sim"))
        self.assertTrue(self.ler().confirmada)

    def test_ignora_marca_falsa_ou_fora_de_ordem(self):
        for autor in (1, 5):
            self.assertIsNone(rodada.ler([comentario(1, self.texto, autor)], 3, lambda _: True))
        segunda = self.texto.replace("grilling 1 grilling", "grilling 2 grilling")
        self.assertIsNone(rodada.ler([comentario(1, segunda)], 1, lambda _: True))
        self.lista.append(comentario(11, segunda))
        self.assertEqual(self.ler().id, 10)
        self.lista.append(comentario(12, "Rodada 1: sim"))
        for marca in (
            self.texto,
            segunda.replace("2 grilling", "3 grilling"),
            segunda.replace("grilling", "wayfinder", 1),
        ):
            with self.subTest(marca=marca.splitlines()[0]):
                self.assertEqual(rodada.ler([*self.lista, comentario(13, marca)], 1, lambda _: True).id, 10)

    def test_so_o_dono_confirma_wayfinder_mas_colaborador_responde_destino(self):
        for fase in ("destino", "largura", "final"):
            lista = [comentario(1, f"<!-- entrevista wayfinder 1 {fase} -->\nPergunta", 3)]
            lista.append(dict(comentario(2, "Rodada 1: editada"), updated_at="depois"))
            lista.append(dict(comentario(3, "Rodada 1: bot"), user=dict(id=3, type="Bot")))
            lista.append(dict(comentario(4, "Rodada 1: serviço"), user=dict(id=3, type="Webhook")))
            lista.extend([comentario(5, "Rodada 1: sim", 2), comentario(6, "Rodada 1: sim", 3)])
            atual = rodada.ler(lista, 3, lambda _: True)
            self.assertEqual(atual.resposta_id, 6 if fase == "final" else 5)
            self.assertEqual(atual.confirmada, fase == "final")

    def test_colaborador_pode_confirmar_grilling_sem_trocar_de_entrevista(self):
        lista = [
            comentario(1, "<!-- entrevista wayfinder 1 destino -->\nPergunta"),
            comentario(2, "Rodada 1: sim"),
            comentario(3, "<!-- entrevista grilling 2 final -->\nLista"),
        ]
        self.assertEqual(rodada.ler(lista, 1, lambda _: True).numero, 1)
        lista[0] = comentario(1, self.texto)
        lista.append(comentario(4, "Rodada 2: sim", 2))
        self.assertTrue(rodada.ler(lista, 1, lambda _: True).confirmada)

    def test_fases_e_pendencias_visiveis(self):
        self.assertIn("Depois:** Prazo", self.texto)
        self.assertIn("Nenhuma decisão ainda.", self.texto)
        self.assertIn("Decisões da entrevista", self.texto)
        self.assertEqual(rodada.fases("wayfinder", None), {"destino"})
        destino = rodada.Rodada("wayfinder", 1, "destino", "", 1)
        self.assertEqual(rodada.fases("wayfinder", destino), {"destino", "largura"})
        self.assertEqual(
            rodada.fases("wayfinder", rodada.Rodada("wayfinder", 2, "largura", "", 2)), {"largura", "final", "claro"}
        )
        self.assertEqual(rodada.fases("grilling", self.ler()), {"grilling", "final"})
        with self.assertRaises(Recusa):
            rodada.montar("grilling", 1, dict(proposta(), linguagem=[*proposta()["linguagem"], "extra"]), None)

    def test_fecho_sem_pendencias_e_sem_secao_reservada(self):
        fim = dict(fase="final", decisoes=["Por envio"], depois=[], perguntas=[])
        texto = rodada.montar("grilling", 2, fim, self.ler())
        self.assertIn("Lista final", texto)
        self.assertIn("- Por envio", texto)
        for alteracao in (
            dict(decisoes=[]),
            dict(depois=["Prazo"]),
            dict(perguntas=[["Quando?", "Hoje"]]),
            dict(decisoes=["<details>"]),
        ):
            with self.subTest(alteracao=alteracao), self.assertRaises(Recusa):
                rodada.montar("grilling", 2, dict(fim, **alteracao), self.ler())
        anterior = rodada.Rodada("wayfinder", 2, "largura", "", 2)
        claro = dict(fim, fase="claro", decisoes=[])
        texto = rodada.montar("wayfinder", 3, claro, anterior)
        self.assertIn("Não precisa de mapa", texto)
        self.assertNotIn("Lista final", texto)
        self.assertFalse(rodada.Rodada("wayfinder", 3, "claro", "", 3, "sim").confirmada)

    def test_limite_do_corpo_publicado(self):
        dados = dict(proposta(), decisoes=["a"])
        corpo = rodada.montar("grilling", 1, dados, None).partition("\n")[2]
        dados["decisoes"][0] += "x" * (60000 - len(corpo))
        self.assertEqual(len(rodada.montar("grilling", 1, dados, None).partition("\n")[2]), 60000)
        dados["decisoes"][0] += "x"
        with self.assertRaises(Recusa):
            rodada.montar("grilling", 1, dados, None)

    def test_duas_portas_preservam_decisoes_e_prefixo_da_rodada(self):
        lista = []
        atual = None
        for n, fase in enumerate(("destino", "largura", "final"), 1):
            dados = dict(proposta(), fase=fase)
            if n > 1:
                dados["decisoes"] = ["Prazo por envio"]
            if fase == "final":
                dados.update(perguntas=[], depois=[], mapa=plano())
            texto = rodada.montar("wayfinder", n, dados, atual)
            lista.append(comentario(2 * n, texto))
            atual = rodada.ler(lista, 1, lambda _: True)
            pagina = ponte_rodada.html(atual.texto, False)
            titulo = "Lista final" if fase == "final" else "Decisões da entrevista"
            for porta in (texto, pagina):
                self.assertIn(titulo, porta)
                self.assertIn("Prazo por envio" if n > 1 else "Nenhuma decisão ainda.", porta)
                self.assertIn(f"Rodada {n}:", porta)
            if fase == "final":
                self.assertNotIn("Plano para retomada", pagina)
                self.assertEqual(atual.plano, plano())
            else:
                self.assertIn("No GitHub", texto)
                self.assertIn("Na página", pagina)
            if n == 1:
                lista.append(comentario(3, "Rodada 1: sim"))
            else:
                ponte_rodada.sincronizar(
                    atual, lambda *_: "sim", lambda resposta, i=2 * n + 1: lista.append(comentario(i, resposta))
                )
            atual = rodada.ler(lista, 1, lambda _: True)
            self.assertEqual(atual.resposta, "sim")
            self.assertEqual(atual.confirmada, fase == "final")

    def test_lavish_nao_reenvia(self):
        pagina, enviar = Mock(), Mock()
        pagina.return_value = "sim"
        ponte_rodada.sincronizar(self.ler(), pagina, enviar)
        enviar.assert_called_once_with("Rodada 1: sim")
        self.lista.append(comentario(11, "Rodada 1: sim"))
        ponte_rodada.sincronizar(self.ler(), pagina, enviar)
        enviar.assert_called_once()
        self.assertTrue(pagina.call_args.args[1])
        self.assertNotIn("<script>roubo", ponte_rodada.html("<script>roubo", False))

    def test_sem_linguagem_e_link_interno(self):
        for linguagem in ([], ["a", "b", "c", "http://host/session/abc"]):
            with self.assertRaises(Recusa):
                rodada.montar("grilling", 1, dict(proposta(), linguagem=linguagem), None)

    @patch("scripts.fabrica.etapa.privacidade")
    def test_queda_depois_de_criar_e_repeticao(self, _):
        git = Git()
        with self.assertRaises(TimeoutError):
            cartografia.criar(git, 42, 1, plano())
        for _ in range(2):
            cartografia.criar(git, 42, 1, plano())
        self.assertEqual(
            [x["labels"] for x in git.issues], [["wayfinder:map"], ["wayfinder:research"], ["wayfinder:grilling"]]
        )
        self.assertEqual(git.relacoes["issues/1/sub_issues"], [{"id": 102}, {"id": 103}])
        self.assertEqual(git.relacoes["issues/3/dependencies/blocked_by"], [{"id": 102}])
