import io
from contextlib import redirect_stdout
from datetime import timedelta
from unittest import main, mock
from urllib.parse import quote

from scripts.fabrica import atualiza_espera, descoberta, destravar, espera_conserto, estado, fila, investigacao, laco
from scripts.fabrica import diagnostico as d
from scripts.fabrica import laudo, liberacao, principal_quebrada, recibo, tentativas
from scripts.fabrica.test_destravar import AGORA, REDE
from scripts.fabrica.test_investigacao import CHAVE, DEFEITO, FEITO, Caso, Repo
from scripts.freios.github_api import ErroDoGitHub

ESPERA = estado.ESPERA_CONSERTO
MARCA = f"<!-- fabrica:conserto chave={quote(CHAVE)} causa=chave-ausente -->"


class Consertos(Repo):
    entrados = ()
    refs_mesclada = None
    declarado = ""

    def escrever(self, metodo, rota, corpo):
        if (metodo, rota) == ("PATCH", "issues/7"):
            self.escritas.append((metodo, rota, corpo))
            return None
        return super().escrever(metodo, rota, corpo)

    def pedir(self, metodo, rota, corpo=None):
        if (metodo, rota) == ("GET", "pulls/300"):
            casa = {"repo": {"full_name": self.repositorio}}
            base = casa | {"ref": "main"}
            url = f"https://github.com/{self.repositorio}/issues/"
            corpo_da_pr = "\n".join(f"Closes {url}{numero}" for numero in self.entrados)
            return dict(number=300, merged_at="2026-12-31T04:00:00Z", base=base, head=casa, body=corpo_da_pr)
        if (metodo, rota) == ("GET", "pulls/301"):
            casa = {"repo": {"full_name": self.repositorio}}
            execucao = f"https://github.com/{self.repositorio}/actions/runs/99"
            corpo_da_pr = f"Refs #100\n\n{self.declarado}\n\nBuilt unattended by [this run]({execucao})."
            lados = dict(base=casa | {"ref": "main"}, head=casa | {"ref": "agent/issue-100-99"})
            return dict(number=301, merged_at=self.refs_mesclada, body=corpo_da_pr, **lados)
        return super().pedir(metodo, rota, corpo)

    def todas(self, rota):
        if rota != "issues/100/timeline":
            return super().todas(rota)
        url = f"https://api.github.com/repos/{self.repositorio}/pulls/301"
        citada = {"number": 301, "pull_request": {"url": url}}
        return [{"event": "cross-referenced", "source": {"issue": citada}}]

    def graphql(self, consulta, variaveis):
        numero = variaveis["numero"]
        casa = {"nameWithOwner": self.repositorio}
        fechadas = {"nodes": [{"number": numero, "repository": casa}]}
        closer = {"number": 300, "repository": casa, "closingIssuesReferences": fechadas}
        evento = {"createdAt": "2026-12-31T04:00:00Z", "closer": closer if numero in self.entrados else None}
        return {"repository": {"issue": {"timelineItems": {"nodes": [evento]}}}}

    def fechar(self, numero, *, entrou, motivo="completed"):
        self.issues[numero - 100] |= dict(state="closed", state_reason=motivo, closed_at="2026-12-31T04:00:00Z")
        if entrou:
            self.entrados = (*self.entrados, numero)


class Esperando(Caso):
    def parar_em(self, da_pr):
        self.api = Consertos(da_pr, "agent-implement-pr.yml")
        self.falhar()

    def esperar(self, da_pr=False):
        self.parar_em(da_pr)
        self.escolher()
        self.aplicar(FEITO)

    def vigiar(self):
        with redirect_stdout(io.StringIO()) as saida:
            avisos = espera_conserto.vigiar(self.contexto())
        self.saida = saida.getvalue() + "".join(avisos)

    def falhar_de_novo(self, achado):
        self.achado, self.api.marcas = achado, [m for m in self.api.marcas if m == ESPERA] + [estado.ATIVA]
        self.api.execucao["id"] = 56
        self.api.execucao["run_attempt"] = 1
        self.falhar()


class Espera(Esperando):
    def test_item_espera_o_conserto_com_o_numero_escrito(self):
        for da_pr in (False, True):
            with self.subTest(da_pr=da_pr):
                self.esperar(da_pr)
                self.assertEqual([ESPERA], self.api.marcas)
                self.assertIn("Espera o conserto #100", self.ultimo())
                self.assertIn("- Quem resolve: Fábrica", self.ultimo())
                antes = len(self.api.escritas)
                self.agora = AGORA + timedelta(hours=7)
                self.varrer()
                self.vigiar()
                self.assertIsNone(self.escolher())
                self.assertEqual(antes, len(self.api.escritas))
                self.agora = AGORA

    def test_conserto_ja_aberto_faz_esperar_sem_gastar_diagnostico(self):
        self.parar_em(da_pr=False)
        self.api.nova(MARCA, [investigacao.ETIQUETA])
        self.assertIsNone(self.escolher())
        self.assertEqual([ESPERA], self.api.marcas)
        self.assertIn("Já há um conserto desta causa. Espera o conserto #100", self.ultimo())
        antes = len(self.api.escritas)
        self.assertIsNone(self.escolher())
        self.assertEqual(antes, len(self.api.escritas))

    def test_teto_do_dia_segura_o_diagnostico_mas_nao_a_espera(self):
        self.usadas = 20
        self.parar_em(da_pr=False)
        self.assertIsNone(self.escolher())
        self.assertEqual([estado.ATIVA], self.api.marcas)
        self.api.nova(MARCA, [investigacao.ETIQUETA])
        self.assertIsNone(self.escolher())
        self.assertEqual([ESPERA], self.api.marcas)
        self.assertIn("Espera o conserto #100", self.ultimo())

    def test_conserto_aberto_vence_o_fechado_da_mesma_causa(self):
        self.parar_em(da_pr=False)
        self.api.nova(MARCA, [investigacao.ETIQUETA], "closed")
        self.api.nova(MARCA, [investigacao.ETIQUETA])
        self.assertIsNone(self.escolher())
        self.assertIn("Espera o conserto #101", self.ultimo())

    def test_pr_que_espera_nao_fecha_a_fila(self):
        marcas = [{"name": estado.ATIVA}, {"name": ESPERA}]
        self.assertEqual(0, fila.pendentes([{"labels": marcas}]))
        self.assertEqual(0, fila.pendentes([{"labels": marcas[1:]}]))
        self.assertEqual(1, fila.pendentes([{"labels": marcas[:1]}]))


class Entrou(Esperando):
    def test_itens_voltam_a_fila_pelo_caminho_normal(self):
        for da_pr, etiqueta in ((False, fila.ESPERA), (True, "agent:implement")):
            with self.subTest(da_pr=da_pr):
                self.esperar(da_pr)
                self.api.fechar(100, entrou=True)
                self.vigiar()
                self.assertEqual([etiqueta], self.api.marcas)
                self.assertIn("O conserto #100 entrou na main", self.ultimo())
                self.assertFalse(self.recibos()[-1].achado.travada)

    def test_pr_da_fabrica_com_refs_conta_como_entrada_quando_a_issue_fecha(self):
        for mesclada, etiqueta in (("2026-12-31T03:00:00Z", fila.ESPERA), (None, estado.ATIVA)):
            with self.subTest(mesclada=mesclada):
                self.esperar()
                self.api.refs_mesclada = mesclada
                self.vigiar()
                self.assertEqual([ESPERA], self.api.marcas)
                self.api.fechar(100, entrou=False)
                self.vigiar()
                self.assertEqual([etiqueta], self.api.marcas)

    def test_mesma_falha_depois_do_conserto_chama_o_dono(self):
        self.esperar()
        self.api.fechar(100, entrou=True)
        self.vigiar()
        self.falhar_de_novo(DEFEITO)
        self.assertEqual([estado.PESSOA], self.api.marcas)
        self.assertIn("- Quem resolve: dono", self.ultimo())
        self.assertIn("#100", self.ultimo())
        self.assertIn(CHAVE, self.ultimo())

    def test_mesma_causa_achada_pelo_diagnostico_chama_o_dono(self):
        self.esperar()
        self.api.fechar(100, entrou=True)
        self.vigiar()
        self.falhar_de_novo(d.Diagnostico(d.DEFEITO, "traceback: outro", "x"))
        self.assertEqual([estado.ATIVA], self.api.marcas)
        with mock.patch.object(d, "ler", lambda *a: self.lida):
            self.assertEqual((7, "56:1"), laudo.escolher(self.contexto()))
        self.aplicar(FEITO, execucao="56:1")
        self.assertEqual([estado.PESSOA], self.api.marcas)
        self.assertIn("#100", self.ultimo())
        self.assertIn(FEITO["causa"], self.ultimo())
        self.assertEqual(1, len(self.api.issues))

    def test_outro_conserto_fechado_da_mesma_causa_nao_esconde_o_que_entrou(self):
        self.parar_em(da_pr=False)
        self.api.nova(MARCA, [investigacao.ETIQUETA], "closed")
        self.api.nova(MARCA, [investigacao.ETIQUETA])
        self.assertIsNone(self.escolher())
        self.api.fechar(101, entrou=True)
        self.vigiar()
        self.falhar_de_novo(d.Diagnostico(d.DEFEITO, "traceback: outro", "x"))
        with mock.patch.object(d, "ler", lambda *a: self.lida):
            self.assertEqual((7, "56:1"), laudo.escolher(self.contexto()))
        self.aplicar(FEITO, execucao="56:1")
        self.assertEqual([estado.PESSOA], self.api.marcas)
        self.assertIn("conserto #101", self.ultimo())

    def test_outra_falha_passageira_segue_o_caminho_normal(self):
        self.esperar()
        self.api.fechar(100, entrou=True)
        self.vigiar()
        self.falhar_de_novo(REDE)
        self.assertEqual([fila.ESPERA], self.api.marcas)

    def test_parada_da_main_fecha_quando_o_conserto_entra(self):
        self.esperar()
        self.api.marcas.append(principal_quebrada.ETIQUETA)
        self.api.fechar(100, entrou=True)
        self.vigiar()
        self.assertIn(("PATCH", "issues/7", {"state": "closed", "state_reason": "completed"}), self.api.escritas)
        self.assertNotIn(fila.ESPERA, self.api.marcas)


class SoFaltaAProva(Esperando):
    def entregar(self, declarado=liberacao.CAMPO):
        self.api.refs_mesclada, self.api.declarado = "2026-12-31T03:00:00Z", declarado

    def test_item_volta_a_fila_com_o_conserto_ainda_aberto(self):
        for da_pr, etiqueta in ((False, fila.ESPERA), (True, "agent:implement")):
            with self.subTest(da_pr=da_pr):
                self.esperar(da_pr)
                self.entregar()
                self.vigiar()
                self.assertEqual([etiqueta], self.api.marcas)
                self.assertEqual("open", self.api.issues[0]["state"])
                self.assertIn("O conserto #100 entrou na main", self.ultimo())

    def test_falta_parte_do_pedido_continua_esperando_com_o_motivo_na_issue(self):
        for declarado in ("Entrega: parcial", ""):
            with self.subTest(declarado=declarado):
                self.esperar()
                self.entregar(declarado)
                self.vigiar()
                self.vigiar()
                self.assertEqual([ESPERA], self.api.marcas)
                avisos = [c["body"] for c in self.api.comentarios if "fabrica:espera-prova" in c["body"]]
                self.assertEqual(1, len(avisos))
                self.assertIn(f"a PR não declara só `{liberacao.CAMPO}`", avisos[0])

    def test_mesma_falha_depois_chama_o_dono_em_vez_de_esperar_de_novo(self):
        self.esperar()
        self.entregar()
        self.vigiar()
        self.falhar_de_novo(d.Diagnostico(d.DEFEITO, "traceback: outro", "x"))
        with mock.patch.object(d, "ler", lambda *a: self.lida):
            self.assertEqual((7, "56:1"), laudo.escolher(self.contexto()))
        self.aplicar(FEITO, execucao="56:1")
        self.assertEqual([estado.PESSOA], self.api.marcas)

    def test_quem_nao_esperou_vai_ao_chief_e_nao_espera_o_que_ja_entrou(self):
        self.parar_em(da_pr=False)
        self.api.nova(MARCA, [investigacao.ETIQUETA])
        self.entregar()
        self.assertIsNone(self.escolher())
        self.assertEqual([estado.BLOQUEIO], self.api.marcas)
        self.assertIn("já há o conserto #100", self.ultimo())


class NaoEntrou(Esperando):
    def test_conserto_fechado_sem_entrar_devolve_ao_diagnostico(self):
        for motivo in ("not_planned", "completed"):
            with self.subTest(motivo):
                self.esperar()
                self.api.fechar(100, entrou=False, motivo=motivo)
                self.vigiar()
                self.assertEqual([estado.ATIVA], self.api.marcas)
                self.assertIn("fechou sem entrar", self.ultimo())
                self.assertEqual((7, "55:1"), self.escolher())
                self.assertIsNone(self.escolher())
                self.aplicar(FEITO)
                self.assertEqual(2, len(self.api.issues))
                self.assertIn("Espera o conserto #101", self.ultimo())


class UmaEtiqueta(Esperando):
    def test_item_que_ja_tinha_as_duas_e_acertado_na_primeira_rodada(self):
        for da_pr in (False, True):
            with self.subTest(da_pr=da_pr):
                self.esperar(da_pr)
                self.api.marcas = [estado.ATIVA, ESPERA]
                self.vigiar()
                self.assertEqual([ESPERA], self.api.marcas)

    def test_robo_que_volta_a_trabalhar_tira_a_espera(self):
        escritas = []
        final = estado.trocar({ESPERA}, estado.ATIVA, lambda *a: escritas.append(a))
        self.assertEqual(estado.ATIVA, final)
        self.assertEqual([(True, estado.ATIVA), (False, ESPERA)], escritas)

    def test_quem_espera_continua_parado_para_o_laco_e_a_atualizacao(self):
        self.assertIn(ESPERA, laco.OCUPADA)
        self.assertIn(ESPERA, atualiza_espera.OCUPADA)
        issue = {"state": "open", "labels": [{"name": ESPERA}]}
        self.assertTrue(principal_quebrada.em_tratamento(issue))
        self.assertIn(ESPERA, descoberta.IMPEDEM)

    def test_conserto_que_some_sem_marca_de_espera_nao_deixa_o_item_sem_dono(self):
        self.esperar()
        self.api.comentarios.append(Marca.comentario(self, recibo.ENTROU))
        self.vigiar()
        self.assertEqual([estado.ATIVA], self.api.marcas)
        self.assertFalse(destravar.retomada(self.api, 7, self.api.comentarios[-1]))
        self.assertIn("acabou sem registro", self.ultimo())

    def test_item_ja_em_andamento_sai_da_espera_sem_comentario_novo(self):
        self.esperar()
        self.api.marcas = [estado.ATIVA, ESPERA]
        self.api.comentarios.append(Marca.comentario(self, recibo.ENTROU))
        antes = len(self.api.comentarios)
        self.vigiar()
        self.assertEqual([estado.ATIVA], self.api.marcas)
        self.assertEqual(antes, len(self.api.comentarios))

    def test_comentario_que_falha_nao_deixa_o_item_preso_em_andamento(self):
        self.esperar()
        self.api.fechar(100, entrou=False)
        with mock.patch.object(destravar, "gravar", side_effect=ErroDoGitHub("fora do ar")):
            self.vigiar()
        self.api.eventos.append(self.api.marcado(AGORA + timedelta(minutes=1)))
        self.agora = AGORA + timedelta(minutes=2)
        self.vigiar()
        self.assertEqual([estado.ATIVA], self.api.marcas)
        self.assertFalse(destravar.retomada(self.api, 7, self.api.comentarios[-1]))

    def test_item_fechado_perde_a_espera(self):
        self.esperar()
        pedir = self.api.pedir

        def fechado(metodo, rota, corpo=None):
            lido = pedir(metodo, rota, corpo)
            return lido | {"state": "closed"} if (metodo, rota) == ("GET", "issues/7") else lido

        self.api.pedir = fechado
        self.vigiar()
        self.assertEqual([], self.api.marcas)

    def test_pr_que_o_chief_segura_continua_so_esperando(self):
        self.esperar()
        self.api.fechar(100, entrou=True)
        self.api.marcas.append("agent:chief")
        self.vigiar()
        self.assertEqual([ESPERA, "agent:chief"], self.api.marcas)


class Marca(Esperando):
    def comentario(self, tipo, extra=""):
        nova = tentativas.Tentativa(7, "", DEFEITO, "55:1")
        corpo = f"{tentativas.recibo(nova)}\n-\n{recibo.marca_do_conserto(tipo, 100)}\n{extra}"
        return {"body": corpo, "user": {"login": recibo.BOT}, "created_at": AGORA.isoformat()}

    def test_so_a_desistencia_libera_outro_pedido_de_diagnostico(self):
        pedido = self.comentario(recibo.ESPERA, laudo.PEDIDO)
        for tipo, segue_pedido in ((recibo.ESPERA, True), (recibo.ENTROU, True), (recibo.DESISTIU, False)):
            with self.subTest(tipo):
                self.assertIs(segue_pedido, laudo.ja_pedido([pedido, self.comentario(tipo)], "55:1"))

    def test_so_a_marca_de_espera_segura_o_item(self):
        for tipo in (recibo.ENTROU, recibo.DESISTIU):
            with self.subTest(tipo):
                self.esperar()
                self.api.comentarios.append(self.comentario(tipo))
                self.vigiar()
                self.assertEqual([estado.ATIVA], self.api.marcas)

    def test_item_que_alguem_moveu_perde_a_espera(self):
        self.esperar()
        self.api.marcas = [estado.BLOQUEIO, ESPERA]
        self.vigiar()
        self.assertEqual([estado.BLOQUEIO], self.api.marcas)

    def test_execucao_nova_desfaz_a_espera(self):
        self.esperar()
        self.api.eventos.append(self.api.marcado(AGORA + timedelta(minutes=1), numero=101))
        self.vigiar()
        self.assertEqual([estado.ATIVA], self.api.marcas)

    def test_execucao_nova_que_falha_tira_a_espera_antes_de_decidir(self):
        self.esperar()
        self.falhar_de_novo(REDE)
        self.assertEqual([fila.ESPERA], self.api.marcas)

    def test_mesma_falha_antes_de_o_conserto_entrar_nao_chama_o_dono(self):
        self.esperar()
        self.falhar_de_novo(DEFEITO)
        self.assertEqual([estado.ATIVA], self.api.marcas)
        self.assertIsNone(laudo.escolher(self.contexto()))
        self.assertEqual([ESPERA], self.api.marcas)

    def test_item_ilegivel_nao_derruba_a_conferencia(self):
        self.esperar()
        with mock.patch.object(destravar, "ler_parada", side_effect=ValueError("ilegível")):
            self.vigiar()
        self.assertIn("#7 não teve o conserto conferido", self.saida)

    def test_o_comando_do_fluxo_libera_quem_esperava(self):
        self.esperar()
        self.api.fechar(100, entrou=True)
        saida = self.pasta / "saida"
        ambiente = dict(FABRICA_DESTRAVA="ligada", FABRICA_FILA="ligada", MUTACAO_PAT="x", GITHUB_OUTPUT=str(saida))
        with mock.patch.object(laudo, "Cliente", lambda _: self.api), redirect_stdout(io.StringIO()):
            laudo.main("escolher", ambiente)
        self.assertEqual([fila.ESPERA], self.api.marcas)


if __name__ == "__main__":
    main()
