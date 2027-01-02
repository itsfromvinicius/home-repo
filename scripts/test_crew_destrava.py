import json
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock

from scripts.fabrica import espera_fluxo, paradas_do_dono
from scripts.fabrica import test_espera_sim as espera
from scripts.fabrica.test_passo import HEAD, VELHO
from scripts.fabrica.test_rigor import Protegida, oficial
from scripts.freios.github_api import ErroDoGitHub
from scripts.test_crew_decisoes import DecisoesCase, ha

atualiza_falha, espera_sim = paradas_do_dono.atualiza_falha, paradas_do_dono.espera_sim
estado, pergunta_do_dono = paradas_do_dono.estado, paradas_do_dono.pergunta_do_dono

BOT = "github-actions[bot]"
CARTAO = "## Para decidir\n- **Muda:** a trava fica mais firme\n- **Blast Radius:** a Fábrica para\n- **Desfazer:** reverter a PR\n- **Recomendo:** aprovar, o teste passou\n"
PRODUTO = dict(
    pergunta="Qual regra vale?",
    opcoes=["Avisar", "Calar"],
    recomendada="Avisar",
    motivo="o dono vê",
    se_errar="Volta fácil.",
)


class Fabrica:
    repositorio = "dono/home-repo"

    def __init__(self, etiquetas=(estado.PESSOA,), pr=True):
        self.numero, self.e_pr, self.estado = 7, pr, "open"
        self.etiquetas = set(etiquetas)
        self.comentarios, self.eventos, self.escritas, self.caido = [], [], [], False
        self.pr = dict(number=7, state="open", body=CARTAO, head=dict(sha=HEAD, ref="ramo"), labels=[])

    def comentar(self, corpo, autor=BOT, associacao="NONE"):
        self.comentarios.append(
            dict(id=len(self.comentarios) + 1, body=corpo, user=dict(login=autor), author_association=associacao)
        )

    def item(self):
        dados = dict(number=self.numero, state=self.estado, labels=[{"name": nome} for nome in sorted(self.etiquetas)])
        return dict(dados, pull_request={}) if self.e_pr else dados

    def todas(self, caminho):
        return {"issues/7/comments": self.comentarios, "issues/7/events": self.eventos}[caminho]

    def ler(self, caminho):
        if caminho.startswith("issues?"):
            return [self.item()] if estado.PESSOA in self.etiquetas and self.estado == "open" else []
        if caminho.startswith(("git/ref/", "contents/")):
            return dict(object=dict(sha=HEAD), encoding="base64", content="", sha=HEAD)
        return {"issues/7": self.item, "pulls/7": lambda: self.pr}[caminho]()

    def pedir(self, metodo, caminho, corpo=None):
        if self.caido:
            raise ErroDoGitHub("o GitHub respondeu 500")
        if metodo == "GET":
            return self.ler(caminho)
        self.escritas.append((metodo, caminho, corpo))
        if caminho == "issues/7/comments":
            return self.comentar(corpo["body"], "dono", "OWNER")
        if metodo == "PATCH":
            return self.pr.update(corpo)
        if metodo == "DELETE":
            return self.etiquetas.discard(caminho.rsplit("/", 1)[1])
        self.etiquetas.update(corpo["labels"])
        self.eventos.append(
            dict(event="labeled", label=dict(name=corpo["labels"][0]), created_at="2999-01-01T00:00:00+00:00")
        )


class Caso(DecisoesCase):
    def setUp(self):
        super().setUp()
        self.t = self.crew.module("crew_destrava")
        self.sim = self.crew.module("crew_sim")

    def destrava(self):
        return [d for d in self.crew.decisions().values() if d.get("destrava")]

    def aberta(self):
        (achada,) = [d for d in self.destrava() if d["status"] == "open"]
        return achada

    def responde(self, opcao, **pedido):
        ident = self.aberta()["id"]
        self.responder(ident, opcao=opcao, confirmado=True, **pedido)
        self.mudar(ident, answered_at=ha(31))
        return ident

    def avisos(self, trecho):
        return [a for a in self.told_chief() if trecho in a]

    def de(self, ident):
        return self.crew.decisions()[ident]

    def recibo(self, ident):
        return [passo.get("fabrica") for passo in self.d.feita(self.de(ident), None, {})["passos"]]


class Produto(Caso):
    def parada(self, bloco=PRODUTO):
        api = Fabrica()
        texto = pergunta_do_dono.escrever(bloco) if bloco else "Keep A or B?"
        api.comentar(f"{atualiza_falha.PERGUNTA}\n\n{texto}")
        api.comentar(espera_sim.marca(HEAD, espera_sim.RESPOSTA))
        api.eventos.append(dict(event="labeled", label=dict(name=estado.PESSOA), created_at=ha(1)))
        return api

    def perguntada(self):
        api = self.parada()
        self.t.varrer(api)
        return api

    def test_do_needs_a_human_ao_pedido_de_atualizar(self):
        api = self.perguntada()
        d = self.aberta()
        self.assertEqual(["Avisar", "Calar"], [o["nome"] for o in d["opcoes"]])
        ident = self.responde("Calar", texto="porque sim, segredo meu")
        self.t.aplicar(api)
        self.assertIn("«Calar»", api.pr["body"])
        self.assertNotIn("segredo meu", json.dumps(api.escritas, ensure_ascii=False))
        self.assertEqual({estado.ATUALIZAR}, api.etiquetas)
        self.assertTrue(self.avisos("segredo meu"))
        self.assertIn("Fábrica destravada", [p["nome"] for p in self.d.feita(self.de(ident), None, {})["passos"]])

    def test_a_mesma_parada_pergunta_uma_vez_e_toque_repetido_aplica_uma_vez(self):
        api = self.perguntada()
        self.t.varrer(api)
        self.assertEqual(1, len(self.destrava()))
        versao = self.aberta()["at"]
        ident = self.responde("Calar")
        self.responder(ident, opcao="Calar", versao=versao)
        self.t.aplicar(api)
        self.t.aplicar(api)
        self.t.varrer(api)
        self.assertEqual(3, len(api.escritas))
        self.assertEqual(1, len(self.destrava()))

    def test_queda_entre_a_resposta_e_o_github_termina_sem_repetir(self):
        api = self.perguntada()
        ident = self.responde("Calar")
        api.caido = True
        self.t.aplicar(api)
        self.t.aplicar(api)
        self.assertEqual(1, len(self.avisos("não deu")))
        self.assertEqual([None, "nao"], self.recibo(ident))
        api.caido = False
        self.t.aplicar(api)
        self.assertEqual([None, "sim"], self.recibo(ident))
        self.assertEqual(3, len(api.escritas))
        self.assertIsNone(self.de(ident)["recusada_at"])

    def test_queda_depois_de_pedir_a_etapa_nao_pede_de_novo(self):
        api = self.perguntada()
        ident = self.responde("Calar")
        self.t.aplicar(api)
        api.etiquetas.clear()
        self.mudar(ident, aplicada=None)
        self.t.aplicar(api)
        self.assertEqual(3, len(api.escritas))

    def test_commit_novo_recusa_a_resposta(self):
        api = self.perguntada()
        ident = self.responde("Calar")
        api.pr["head"]["sha"] = VELHO
        self.t.aplicar(api)
        self.assertEqual([], api.escritas)
        self.assertEqual("closed", self.de(ident)["status"])
        self.assertTrue(self.avisos("commit novo"))

    def test_sai_da_tela_quando_a_parada_acaba(self):
        for mudanca in (dict(etiquetas=set()), dict(estado="closed")):
            with self.subTest(mudanca):
                api = self.perguntada()
                api.__dict__.update(mudanca)
                self.t.varrer(api)
                self.assertEqual([], self.faltam())

    def test_sem_bloco_ou_com_assunto_proibido_vai_ao_chief_uma_vez(self):
        for bloco in (None, dict(PRODUTO, pergunta="Publicar agora?")):
            with self.subTest(bloco):
                api = self.parada(bloco)
                self.t.varrer(api)
                self.t.varrer(api)
                self.assertEqual([], self.destrava())
        self.assertEqual(1, len(self.avisos("sem bloco")))
        self.assertEqual(1, len(self.avisos("não passa pela tela")))

    def test_bloco_de_quem_nao_escreve_no_repo_nao_vale(self):
        api = self.parada()
        api.comentarios[0].update(user=dict(login="zeca"), author_association="NONE")
        self.t.varrer(api)
        self.assertEqual([], self.destrava())

    def test_sem_conversa_nada_vai_a_tela(self):
        self.t.varrer(self.parada(), conferida=False)
        self.assertEqual([], self.destrava())
        self.assertTrue(self.avisos("não confere quem responde"))

    def test_resposta_fora_da_tela_nao_e_aplicada(self):
        api = self.perguntada()
        self.mudar(self.aberta()["id"], status="answered", answered_at=ha(31), answer="Calar")
        self.t.aplicar(api)
        self.assertEqual([], api.escritas)

    def test_depois_de_seguir_nao_ha_troca(self):
        api = self.perguntada()
        ident = self.responde("Calar")
        self.t.aplicar(api)
        with self.assertRaisesRegex(self.crew.Fail, "desfazer"):
            self.desfazer(ident)
        self.recusa("já foi respondida", ident, opcao="Avisar", trocar=True, versao=self.de(ident)["answered_at"])

    def test_pergunta_velha_nao_sai_por_idade_nem_marca_varias(self):
        self.perguntada()
        d = self.aberta()
        self.mudar(d["id"], at=ha(30 * 86400))
        self.assertEqual([d["id"]], self.faltam())
        self.recusa("duas ou mais", d["id"], marcadas=["Avisar", "Calar"])
        self.assertTrue(self.d.pede_o_dono(d["id"]))


class Travas(Caso):
    parada, perguntada = Produto.parada, Produto.perguntada

    def test_envio_que_nao_e_do_dono_e_recusado_pelo_servidor(self):
        self.perguntada()
        d = self.aberta()
        servidor = self.crew.module("crew_decisoes_servidor")
        casa = servidor.montar(0, ["https://casa.teste"])
        self.addCleanup(casa.server_close)
        casa.conversa = mock.Mock(Recusa=PermissionError)
        casa.conversa.atender.return_value = False
        casa.conversa.dono.side_effect = PermissionError("não é o dono")
        fio = threading.Thread(target=casa.serve_forever, daemon=True)
        fio.start()
        self.addCleanup(casa.shutdown)
        corpo = json.dumps(dict(id=d["id"], versao=d["at"], opcao="Calar")).encode()
        cabecalhos = {"Host": "casa.teste", "Origin": "https://casa.teste", "Content-Type": "application/json"}
        url = f"http://127.0.0.1:{casa.server_address[1]}/api/responder"
        with self.assertRaises(urllib.error.HTTPError) as erro:
            urllib.request.urlopen(urllib.request.Request(url, corpo, cabecalhos), timeout=10)
        self.assertEqual(403, erro.exception.code)
        self.assertEqual("open", self.de(d["id"])["status"])

    def test_texto_escrito_vai_ao_chief_e_nao_aplica_nada(self):
        api = self.perguntada()
        ident = self.aberta()["id"]
        self.responder(ident, texto="pode fazer as duas")
        self.mudar(ident, answered_at=ha(31))
        self.t.aplicar(api)
        self.assertEqual([], api.escritas)
        self.assertTrue(self.avisos("pode fazer as duas"))

    def test_opcao_escolhida_depois_do_texto_e_aplicada(self):
        api = self.perguntada()
        ident = self.aberta()["id"]
        self.responder(ident, texto="qual a diferença?")
        self.mudar(ident, answered_at=ha(40))
        self.t.aplicar(api)
        self.responder(ident, opcao="Calar", trocar=True, versao=self.de(ident)["answered_at"])
        self.mudar(ident, answered_at=ha(31))
        self.t.aplicar(api)
        self.t.aplicar(api)
        self.assertIn("«Calar»", api.pr["body"])
        self.assertEqual(3, len(api.escritas))

    def test_erro_inesperado_avisa_o_chief_e_nao_para_a_rodada(self):
        api = self.perguntada()
        ident = self.responde("Calar")
        for quebra, passo in (("pedir_atualizacao", self.t.aplicar), ("examinar", self.t.varrer)):
            with self.subTest(quebra), mock.patch.object(self.t, quebra, side_effect=ValueError("x")):
                try:
                    passo(api)
                except ValueError:
                    self.fail("o erro de uma parada derrubou a rodada")
        self.assertTrue(self.avisos("não deu"))
        self.assertTrue(self.de(ident)["recusada_at"])
        self.assertTrue(self.avisos("quebrou (ValueError)"))
        self.t.aplicar(api)
        self.assertIn("«Calar»", api.pr["body"])

    def test_parada_nova_sem_pergunta_avisa_mesmo_depois_de_uma_respondida(self):
        api = self.perguntada()
        self.responde("Calar")
        self.t.aplicar(api)
        api.etiquetas = {estado.PESSOA}
        api.eventos.clear()
        self.t.varrer(api)
        self.assertTrue(self.avisos("sem pergunta que a tela entenda"))


class Prototipo(Caso):
    def test_a_escolha_fica_na_issue(self):
        api = Fabrica({estado.PESSOA, "wayfinder:prototype"}, pr=False)
        api.comentar(pergunta_do_dono.escrever(dict(PRODUTO, opcoes=["Versão A", "Versão B"], recomendada="Versão A")))
        self.t.varrer(api)
        self.assertEqual("/prototipo/7", self.d.lista()["faltam"][0]["link"])
        self.responde("Versão B")
        self.t.aplicar(api)
        self.assertIn("«Versão B»", api.comentarios[-1]["body"])
        self.assertEqual({"wayfinder:prototype"}, api.etiquetas)

    def test_outra_parada_vai_ao_chief(self):
        api = Fabrica(pr=False)
        self.t.varrer(api)
        self.assertEqual([], self.destrava())
        self.assertTrue(self.avisos("home-repo#7"))


class Gravavel(Protegida):
    def pedir(self, metodo, caminho, corpo=None):
        if caminho.startswith("issues?"):
            return [self.pedir("GET", "issues/12")] if estado.PESSOA in self.nomes() else []
        if caminho == "issues/12":
            return dict(number=12, state="open", labels=self.pr["labels"], pull_request={})
        if metodo == "POST" and caminho == "pulls/12/reviews":
            return self.revisoes.append(dict(corpo, author_association="OWNER", submitted_at="2027-01-02T00:00:00Z"))
        return super().pedir(metodo, caminho, corpo)

    def todas(self, caminho):
        return self.eventos if caminho == "issues/12/events" else super().todas(caminho)

    def nomes(self):
        return {um["name"] for um in self.pr["labels"]}


class CasoDaMescla(Caso):
    rodar, parada = espera.Espera.rodar, espera.Espera.parada
    editar, posta = espera.Espera.editar, espera.Espera.posta
    nomes, agenda = espera.Espera.nomes, espera.Espera.agenda

    def setUp(self):
        super().setUp()
        self.enterContext(mock.patch.dict("os.environ", GITHUB_ACTIONS=""))
        espera.Espera.setUp(self)
        self.parar(oficial())

    def parar(self, revisao, arquivo=espera.TRAVA, corpo=None):
        self.api = Gravavel(arquivo)
        self.api.pr["body"] = corpo or self.api.pr["body"]
        self.api.revisoes = [revisao]
        self.rodar(self.api)
        self.api.pr.update(state="open", body=CARTAO + "\n## Summary\n" + self.api.pr.get("body", ""))
        self.api.repositorio = getattr(self.api, "repositorio", "dono/home-repo")

    def sims(self):
        return [um["body"] for um in self.api.revisoes if "Sim do dono" in um["body"]]


class SimDaMescla(CasoDaMescla):
    def test_pode_entrar_registra_o_sim_e_a_fabrica_mescla(self):
        self.t.varrer(self.api)
        d = self.aberta()
        self.assertEqual("merge", d["tipo"])
        self.assertIn("a trava fica mais firme", d["saber"])
        self.assertEqual("Desfazer: reverter a PR", d["se_errar"])
        self.recusa("falta confirmar", d["id"], opcao="Pode entrar")
        self.responde("Pode entrar")
        self.t.aplicar(self.api)
        self.t.aplicar(self.api)
        (registro,) = self.sims()
        self.assertIn("Sim do dono: Pode entrar (", registro)
        self.t.varrer(self.api)
        self.assertEqual([], self.avisos("registrado"))
        self.agenda()
        self.assertEqual(set(), self.nomes())

    def test_nao_entra_deixa_parada_e_avisa(self):
        self.t.varrer(self.api)
        self.responde("Não entra", texto="ainda não")
        self.t.aplicar(self.api)
        self.assertEqual([], self.sims())
        self.assertEqual({estado.PESSOA}, self.nomes())
        self.assertIn("«Não entra»", self.api.comentarios[-1]["body"])
        self.assertTrue(self.avisos("ainda não"))

    def test_commit_novo_pergunta_de_novo_sem_dar_o_sim(self):
        self.t.varrer(self.api)
        self.responde("Pode entrar")
        self.api.pr["head"]["sha"] = VELHO
        self.api.revisoes = [oficial(2, head=VELHO)]
        self.t.aplicar(self.api)
        self.assertEqual([], self.sims())
        self.t.varrer(self.api)
        self.assertEqual(VELHO, self.aberta()["destrava"]["sha"])


class SimDoFluxo(Caso):
    def parada(self):
        api = Fabrica(pr=False)
        api.comentar(
            f"<!-- fabrica:fluxo-espera-sim {VELHO} {HEAD} 99 -->\nTexto\n\n{CARTAO}\n- Quer mudar: `.github/workflows/a.yml`\n"
        )
        self.t.varrer(api)
        return api

    def test_entrega_que_ja_nao_espera_nao_perde_a_etiqueta(self):
        api = self.parada()
        self.responde("Pode entrar")
        api.comentarios.clear()
        self.t.aplicar(api)
        self.assertEqual({estado.PESSOA}, api.etiquetas)
        self.assertTrue(self.avisos("já não espera"))

    def test_pode_entrar_publica_pelo_caminho_do_sim(self):
        api = self.parada()
        self.assertIn("a trava fica mais firme", self.aberta()["saber"])
        self.responde("Pode entrar")

        def publica(cliente, pendencia, fala, ambiente):
            cliente.comentar(espera_fluxo.PUBLICADO.format(pendencia.sha), "dono", "OWNER")
            cliente.etiquetas.discard(estado.PESSOA)
            return "url"

        with mock.patch.object(espera_fluxo, "publicar", side_effect=publica) as publicou:
            self.t.aplicar(api)
            self.t.aplicar(api)
        publicou.assert_called_once()
        self.assertTrue(publicou.call_args.args[2].startswith("Pode entrar ("))


if __name__ == "__main__":
    unittest.main()
