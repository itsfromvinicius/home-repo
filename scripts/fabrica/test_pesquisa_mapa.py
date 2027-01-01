import json
import os
import unittest
from unittest.mock import patch

from scripts.fabrica import entrada, estado, etapa, passo_do_mapa as passo
from scripts.fabrica.simulador import Interrompido
from scripts.fabrica.test_entrega import FALSO
from scripts.fabrica.test_etapa import BASE, GitHub
from scripts.fabrica.test_passo_do_mapa import CORPO, REPO, GitHub as Mapa

TEXTO = "# Nota\n\nVeja a [especificação](https://example.org).\n"
LINK = "https://github.com/dono/repo/blob/etapa/2/ETAPA.md"


class Pesquisa(unittest.TestCase):
    def setUp(self):
        self.item = dict(
            number=2,
            tag="step",
            route="requested-step",
            kind="research",
            comment="Descoberta.",
            material={"texto": TEXTO, "learning": {"kind": "none"}},
        )
        self.api = Mapa()
        self.pai = self.api.mapa(autorizado=False)
        self.filha = self.api.filha(2)
        self.filha["labels"].append({"name": estado.ATIVA})
        self.enterContext(patch.object(passo, "Cliente", return_value=self.api))
        self.enterContext(patch.object(entrada, "livre", return_value=True))
        self.enterContext(
            patch.dict(
                os.environ,
                GITHUB_ACTIONS="true",
                GITHUB_JOB="apply",
                ETAPA="agent:research",
                GITHUB_REPOSITORY=REPO,
                VERSOES="{}",
            )
        )
        self.git = GitHub()
        self.enterContext(patch.object(etapa, "api", self.publicar))

    def publicar(self, rota, **dados):
        if rota == "issues/2/comments":
            c = dict(id=88, user={"id": 7}, body=dados["body"])
            self.api.recursos[rota].append(c)
            self.filha["comments"] += 1
            return c
        return self.git(rota, **dados)

    def preparar(self):
        self.filha["labels"][-1]["name"] = os.environ["ETAPA"]
        with (
            patch.object(entrada, "candidatas", return_value=[2]),
            patch.object(entrada, "entregue", return_value=False),
            patch.object(entrada, "ler_issue", return_value={"number": 2}),
            patch.object(entrada, "gh", side_effect=lambda rota: self.api._ler(rota.split("/", 3)[3])),
        ):
            [(_, issue)] = entrada.pedidos_livres(REPO, os.environ["ETAPA"])
        self.filha["labels"][-1]["name"] = estado.ATIVA
        self.assertEqual(issue["mapa"], {"number": 1, "body": self.pai["body"]})
        os.environ["VERSOES"] = json.dumps(entrada.versoes_do_lote([issue]))

    def test_comentario_publicado_precisa_de_id_e_do_texto_integral(self):
        esperado = etapa.resposta(self.item, LINK)
        for alterado in ("Antes.", "Outra."):
            publicado = dict(id=88, body=etapa.resposta(dict(self.item, comment=alterado), LINK))
            with self.subTest(alterado=alterado):
                motivo = passo.concluir(2, publicado, esperado)
                self.assertFalse(self.api.efeitos)
                self.assertIn("incompleta", motivo)
        self.assertIn("incompleta", passo.concluir(2, {"body": esperado}, esperado))
        self.assertFalse(self.api.efeitos)

    def test_reserva_e_tipo_ainda_precisam_autorizar_o_fecho(self):
        self.pai["labels"].append({"name": passo.MAPA})
        for pedido, tipo, ativa in (
            ("research", "research", False),
            ("research", "benchmark", True),
            ("benchmark", "research", True),
            ("prototype", "prototype", True),
        ):
            with self.subTest(pedido=pedido, tipo=tipo, ativa=ativa):
                os.environ["ETAPA"] = "agent:" + pedido
                self.filha["labels"] = [{"name": "wayfinder:" + tipo}]
                if ativa:
                    self.filha["labels"].append({"name": estado.ATIVA})
                link = LINK.replace("ETAPA.md", "prototipo.html") if pedido == "prototype" else LINK
                texto = etapa.resposta(dict(self.item, kind=pedido), link)
                motivo = passo.concluir(2, dict(id=88, body=texto), texto)
                self.assertFalse(self.api.efeitos)
                self.assertIn("reserva ou o tipo", motivo)

    def test_so_entrevista_pedida_fecha_sem_reserva_nem_ciclo(self):
        resposta = (f"https://github.com/{REPO}/issues/2#issuecomment-88", "Decisão confirmada.", None)
        for marcas, aceita in (
            ([passo.ENTREVISTA], False),
            (["agent:grilling"], False),
            ([passo.ENTREVISTA, "agent:grilling"], True),
            ([passo.ENTREVISTA, "agent:grilling", "produto"], True),
        ):
            with self.subTest(marcas=marcas):
                api = Mapa()
                pai = api.mapa(autorizado=False)
                filha = api.filha(2, "grilling")
                filha["labels"] = [{"name": nome} for nome in marcas]
                motivo = passo.fechar(api, pai, filha, resposta)
                self.assertEqual(motivo is None, aceita)
                self.assertEqual(filha["state"], "closed" if aceita else "open")
                self.assertEqual("Decisão confirmada." in pai["body"], aceita)

    def test_bloqueio_novo_impede_ate_o_registro(self):
        self.preparar()
        with patch.object(entrada, "livre", return_value=False):
            etapa.publicar(self.item, REPO, BASE)
        self.assertIn("dependências", self.api.recursos["issues/2/comments"][-1]["body"])
        self.assertFalse(self.api.efeitos)

    def test_aviso_anterior_e_eventos_normais_nao_escondem_a_resposta(self):
        self.api.recursos["issues/2/comments"].append(dict(id=77, user={"id": 7}, body="Aguardando resultado."))
        self.filha["comments"] += 1
        self.enterContext(patch.object(entrada, "entregue", return_value=True))
        self.api.responder(2)
        self.api.recursos["issues/2/events"] = [
            dict(event=e, label=dict(name=estado.ATIVA)) for e in ("labeled", "unlabeled")
        ]
        self.filha["labels"].pop()
        self.pai["labels"].append({"name": passo.MAPA})
        acao = passo.proximo(self.api, self.filha, 7)
        self.assertIsNotNone(acao)
        self.assertTrue(passo.aplicar(self.api, self.pai, self.filha, acao))
        self.assertIn("Descoberta. Segunda linha.", self.pai["body"])
        self.assertEqual(self.filha["state"], "closed")

    def test_mapa_fechado_ou_sem_etiqueta_nao_recebe_registro(self):
        texto = etapa.resposta(self.item, LINK)
        for mudanca in (dict(state="closed"), dict(labels=[])):
            with self.subTest(mudanca=mudanca), patch.dict(self.pai, mudanca):
                motivo = passo.concluir(2, dict(id=88, body=texto), texto)
                self.assertFalse(self.api.efeitos)
                self.assertIn("mapa mudou", motivo)

    def test_ciclo_confere_o_mesmo_pai_e_corpo_antes_de_gravar(self):
        api = Mapa()
        pai = api.mapa(5)
        filha = api.filha(2, pai=5)
        api.responder(2)
        acao = passo.proximo(api, filha, 7)
        for mudanca in (
            dict(body="## Alterado\n" + CORPO),
            dict(parent_issue_url=api.mapa(1)["url"]),
            dict(parent_issue_url=api.mapa(9)["url"]),
        ):
            with self.subTest(mudanca=mudanca):
                mapa_lido = api.pedir("GET", "issues/5")
                alvo = pai if "body" in mudanca else filha
                with patch.dict(alvo, mudanca):
                    self.assertFalse(passo.aplicar(api, mapa_lido, filha, acao))
                    self.assertFalse(api.efeitos)

    def test_edicao_apos_registro_impede_fecho_sem_desfazer_decisao_humana(self):
        for corpo in ("## Alterado", "## Zelo"):
            with self.subTest(corpo=corpo):
                self.conferir_edicao(corpo)

    def conferir_edicao(self, corpo):
        api = Mapa()
        pai = api.mapa()
        filha = api.filha(2)
        api.responder(2)
        acao = passo.proximo(api, filha, 7)
        gravar = api._pela_api

        def editar(metodo, rota, dados):
            gravar(metodo, rota, dados)
            if rota == "issues/1":
                pai["body"] = corpo

        with patch.object(api, "_pela_api", editar):
            self.assertFalse(passo.aplicar(api, api.pedir("GET", "issues/1"), filha, acao))
        self.assertEqual(pai["body"], corpo)
        self.assertEqual(filha["state"], "open")
        self.assertEqual([e[1] for e in api.efeitos], ["issues/1"])

    def test_reserva_cancelada_se_o_mapa_ganha_uma_linha(self):
        self.pai["labels"].append({"name": passo.MAPA})
        self.filha["labels"].pop()
        mapa = self.api.pedir("GET", "issues/1")
        self.pai["body"] += "\nLinha nova."
        self.assertFalse(passo.aplicar(self.api, mapa, self.filha, ("reservar", "agent:research")))
        self.assertFalse(self.api.efeitos)

    def test_retomada_apos_registrar_usa_o_link_da_secao_sem_repetir(self):
        self.preparar()
        self.api.interromper_apos_gravar()
        with self.assertRaises(Interrompido):
            etapa.publicar(self.item, REPO, BASE)
        self.assertEqual(self.filha["state"], "open")
        self.filha["labels"].pop()
        self.pai["labels"].append({"name": passo.MAPA})
        acao = passo.proximo(self.api, self.filha, 7)
        self.assertTrue(passo.aplicar(self.api, self.pai, self.filha, acao))
        self.assertEqual(self.pai["body"].count("issuecomment-88"), 1)
        self.assertEqual([e[1] for e in self.api.efeitos], ["issues/1", "issues/2"])

    def test_entrega_sem_ativar_ciclo(self):
        self.preparar()
        etapa.publicar(self.item, REPO, BASE)
        [arquivo] = self.git.em("git/trees")[0]["tree"]
        self.assertEqual((arquivo["path"], arquivo["content"]), ("ETAPA.md", TEXTO))
        [comentario] = self.api.recursos["issues/2/comments"]
        self.assertIn(f"Descoberta.\n\n[Pesquisa completa]({LINK})", comentario["body"])
        self.assertIn(
            "## Decisions so far\n\n- Descoberta. [Resposta](https://github.com/dono/repo/issues/2#issuecomment-88)",
            self.pai["body"],
        )
        self.assertEqual([e[1] for e in self.api.efeitos], ["issues/1", "issues/2"])
        self.assertEqual(self.filha["state"], "closed")

    def test_benchmark_entrega_protocolo_e_numeros_antes_do_fecho(self):
        os.environ["ETAPA"] = "agent:benchmark"
        self.filha["labels"][0]["name"] = "wayfinder:benchmark"
        self.preparar()
        medicao = dict(
            protocol="Uma amostra.", commands="wc -c", data="  3 exemplo\n", result="3 bytes", limits="Um arquivo."
        )
        self.item.update(kind="benchmark", material=medicao | {"learning": {"kind": "none"}}, comment="Mede 3 bytes.")
        etapa.publicar(self.item, REPO, BASE)
        [arquivo] = self.git.em("git/trees")[0]["tree"]
        bruto = arquivo["content"]
        self.assertTrue(bruto.startswith("## Protocolo\n\nUma amostra."))
        for valor in medicao.values():
            self.assertIn(valor, bruto)
        self.assertIn("Mede 3 bytes. [Resposta]", self.pai["body"])
        self.assertEqual(self.filha["state"], "closed")

    def test_avulsa(self):
        etapa.publicar(self.item, REPO, BASE)
        self.assertFalse(self.api.efeitos)
        self.assertEqual(
            self.api.recursos["issues/2/comments"][0]["body"], f"Descoberta.\n\n[Pesquisa completa]({LINK})"
        )

    def test_recusa_antes_de_gravar(self):
        for campo in (self.item, self.item["material"]):
            for valor in (" ", FALSO, "Veredito: teste"):
                with (
                    patch.dict(campo, {"comment" if campo is self.item else "texto": valor}),
                    self.assertRaises(etapa.Recusa),
                ):
                    etapa.publicar(self.item, REPO, BASE)
        self.assertFalse(self.git.escritas)

    def test_resposta_incompleta(self):
        self.preparar()
        with patch.object(passo, "resultado", return_value=None):
            etapa.publicar(self.item, REPO, BASE)
        self.assertIn("incompleta", self.api.recursos["issues/2/comments"][-1]["body"])
        self.assertEqual(self.pai["body"], CORPO)
        self.assertEqual(self.filha["state"], "open")

    def test_fechamento_humano_preservado(self):
        self.preparar()
        self.filha.update(state="closed", state_reason="not_planned")
        etapa.publicar(self.item, REPO, BASE)
        self.assertEqual(self.filha["state_reason"], "not_planned")
        self.assertEqual(self.pai["body"], CORPO)

    def test_ciclo_recupera_entrega_sem_repetir_registro(self):
        self.preparar()
        with patch.object(passo, "concluir", return_value=None):
            etapa.publicar(self.item, REPO, BASE)
        self.filha["labels"].pop()
        self.pai["labels"].append({"name": passo.MAPA})
        acao = passo.proximo(self.api, self.filha, 7)
        self.assertTrue(passo.aplicar(self.api, self.pai, self.filha, acao))
        self.assertEqual(self.pai["body"].count("issuecomment-88"), 1)
        self.assertEqual(self.filha["state"], "closed")

    def test_sem_secao(self):
        self.pai["body"] = "## Notes"
        self.preparar()
        etapa.publicar(self.item, REPO, BASE)
        self.assertIn("Decisions so far", self.api.recursos["issues/2/comments"][-1]["body"])
        self.assertEqual(self.filha["state"], "open")

    def test_mapa_mudou_desde_a_leitura(self):
        for antes, depois in ((CORPO, CORPO + "!"), (CORPO + "!", CORPO)):
            with self.subTest(antes=antes):
                self.git = GitHub()
                self.pai["body"] = antes
                self.preparar()
                self.pai["body"] = depois
                etapa.publicar(self.item, REPO, BASE)
                self.assertIn("mudou", self.api.recursos["issues/2/comments"][-1]["body"])
                self.assertEqual(self.pai["body"], depois)
                self.assertEqual(self.filha["state"], "open")

    def test_reabertura_impede_fecho_no_ciclo_e_na_entrega(self):
        self.preparar()
        self.api.recursos["issues/2/events"].append({"event": "reopened"})
        etapa.publicar(self.item, REPO, BASE)
        self.filha["labels"].pop()
        self.pai["labels"].append({"name": passo.MAPA})
        acao = passo.proximo(self.api, self.filha, 7)
        if acao:
            passo.aplicar(self.api, self.pai, self.filha, acao)
        self.assertEqual(self.filha["state"], "open")
