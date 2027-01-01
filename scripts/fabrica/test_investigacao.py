from datetime import timedelta
from pathlib import Path
from unittest import main, mock
from urllib.parse import quote

from scripts.fabrica import destravar, estado, investigacao, laudo, principal_quebrada, recibo, tentativas
from scripts.fabrica import diagnostico as d
from scripts.fabrica.test_destravar import AGORA, HEAD, REDE
from scripts.fabrica.test_laudo import COMUM, PERGUNTA, RESOLVIDO, Api, Diagnostico
from scripts.freios.github_api import ErroDoGitHub

CHAVE = "traceback: scripts/fabrica/x.py: KeyError"
DEFEITO = d.Diagnostico(d.DEFEITO, CHAVE, "KeyError: 'a'")
DESCONHECIDA = d.Diagnostico(d.DESCONHECIDA, "desconhecida: Build the ticket", "sem mensagem")
NA_MAIN = d.Diagnostico(d.DEFEITO, "teste-na-principal: scripts.test_x.T", "FAILED (failures=1)")
FEITO = COMUM | {
    "destino": "investigado",
    "destinos": ["conserto", "check"],
    "titulo": "Ler a chave que falta",
    "comando": "python -m unittest scripts.fabrica.test_x",
    "trecho": "KeyError: 'a'",
    "chave": "chave-ausente",
}
MAIOR = FEITO | {"destinos": ["maior"], "tamanho": "Três módulos, cerca de dois dias."}
COM_DONO = FEITO | PERGUNTA | {"destinos": ["conserto", "dono"]}
ULTIMA = principal_quebrada.ULTIMA


class Repo(Api):
    def __init__(self, *args):
        super().__init__(*args)
        self.issues, self.runs = [], []

    def nova(self, corpo, etiquetas, estado_="open", titulo="t"):
        numero = 100 + len(self.issues)
        labels = [{"name": nome} for nome in etiquetas]
        self.issues.append(dict(number=numero, body=corpo, labels=labels, state=estado_, title=titulo, comments=0))
        return self.issues[-1]

    def com_etiqueta(self, rota):
        filtro, pagina = rota.split("&per_page=100&page=")
        nome = filtro.removeprefix("issues?state=all&labels=")
        todas = [i for i in self.issues if any(quote(m["name"]) == nome for m in i["labels"])]
        return todas[(int(pagina) - 1) * 100 : int(pagina) * 100]

    def todas(self, rota):
        assert "?" not in rota, rota
        if rota not in ("issues/7/events", "issues/7/comments"):
            numero = int(rota.split("/")[1])
            return [c for c in self.comentarios if c.get("numero") == numero]
        return super().todas(rota)

    def pedir(self, metodo, rota, corpo=None):
        if (metodo, rota) == ("GET", ULTIMA):
            return {"workflow_runs": self.runs}
        if rota.startswith("issues?state=all&"):
            return self.com_etiqueta(rota)
        lido = super().pedir(metodo, rota, corpo)
        return lido | {"title": "PR", "body": None} if (metodo, rota) == ("GET", "pulls/7") else lido

    def escrever(self, metodo, rota, corpo):
        partes = rota.split("/")
        if rota == "issues":
            self.escritas.append((metodo, rota, corpo))
            return self.nova(corpo["body"], corpo["labels"], titulo=corpo["title"])
        if partes[0] == "issues" and partes[1].isdigit() and partes[1] != "7":
            self.escritas.append((metodo, rota, corpo))
            if partes[2] == "labels":
                self.issues[int(partes[1]) - 100]["labels"] += [{"name": nome} for nome in corpo["labels"]]
            else:
                if self.recusar and self.recusar in rota:
                    raise ErroDoGitHub("o GitHub respondeu 502")
                self.issues[int(partes[1]) - 100]["comments"] += 1
                self.comentarios.append(dict(corpo, user={"login": recibo.BOT}, numero=int(partes[1])))
            return None
        return super().escrever(metodo, rota, corpo)


class Caso(Diagnostico):
    achado = DEFEITO

    def parar_em(self, da_pr):
        self.api = Repo(da_pr, "agent-implement-pr.yml")
        self.falhar()

    def contexto(self):
        self.api.hora = self.agora
        ambiente = dict(FABRICA_DESTRAVA="ligada", FABRICA_FILA="ligada", FABRICA_TETO="20")
        return destravar.Contexto(self.api, self.api, ambiente, self.agora)

    def nomes(self, numero=100):
        return [marca["name"] for marca in self.api.issues[numero - 100]["labels"]]


class Espera(Caso):
    def test_erro_novo_espera_o_diagnostico_em_vez_de_ir_ao_chief(self):
        for achado in (DEFEITO, DESCONHECIDA):
            for da_pr in (False, True):
                with self.subTest(causa=achado.causa, da_pr=da_pr):
                    self.achado = achado
                    self.parar_em(da_pr)
                    self.assertEqual([estado.ATIVA], self.api.marcas)
                    self.assertIn("Espere o diagnóstico automático", self.ultimo())
                    self.assertEqual((7, "55:1"), self.escolher())

    def test_mesma_falha_pela_segunda_vez_e_investigada(self):
        antes = tentativas.Tentativa(7, HEAD, REDE, "54:1")
        self.achado = REDE
        self.api = Repo(True, "agent-review.yml")
        self.api.comentarios = [dict(body=tentativas.recibo(antes), user={"login": recibo.BOT}, id=0)]
        self.falhar()
        self.assertEqual([estado.ATIVA], self.api.marcas)
        lidas = []
        with mock.patch.object(d, "ler", lambda numero, vez: lidas.append(numero) or self.lida):
            self.assertEqual((7, "55:1"), laudo.escolher(self.contexto()))
        self.assertEqual(["55", "54"], lidas)
        dossie = self.pasta / "dossie"
        self.assertIn("Execução 54:1", (dossie / "anteriores.txt").read_text(encoding="utf-8"))
        self.assertIn("Segunda vez da mesma falha: sim", (dossie / "caso.md").read_text(encoding="utf-8"))

    def test_causa_desconhecida_conta_ao_agente_se_ja_aconteceu(self):
        self.achado = DESCONHECIDA
        for chave, dito in ((DESCONHECIDA.chave, "sim"), ("desconhecida: outro passo", "não")):
            with self.subTest(chave):
                antes = tentativas.Tentativa(7, "", DESCONHECIDA._replace(chave=chave, travada=True), "54:1")
                self.api = Repo(False)
                self.api.comentarios = [dict(body=tentativas.recibo(antes), user={"login": recibo.BOT}, id=0)]
                self.falhar()
                with mock.patch.object(d, "ler", lambda *_: self.lida):
                    self.assertEqual((7, "55:1"), laudo.escolher(self.contexto()))
                caso = (self.pasta / "dossie/caso.md").read_text(encoding="utf-8")
                self.assertIn(f"Segunda vez da mesma falha: {dito}", caso)

    def test_limite_com_falhas_diferentes_vai_ao_chief_sem_investigar(self):
        rede = tentativas.Tentativa(7, HEAD, REDE, "53:1")
        cota = tentativas.Tentativa(7, HEAD, REDE._replace(chave="cota"), "54:1")
        self.achado = REDE
        self.api = Repo(True, "agent-review.yml")
        self.api.comentarios = [
            dict(body=tentativas.recibo(antes), user={"login": recibo.BOT}, id=vez)
            for vez, antes in enumerate((rede, cota))
        ]
        self.falhar()
        self.assertIsNone(self.escolher())
        self.parou("limite de tentativas automáticas")

    def test_log_antigo_que_sumiu_nao_impede_o_diagnostico(self):
        self.parar_em(da_pr=False)
        self.api.comentarios.insert(
            0, dict(body=tentativas.recibo(tentativas.Tentativa(7, "", REDE, "54:1")), user={"login": recibo.BOT}, id=9)
        )

        def ler(numero, vez):
            if numero == "54":
                raise ValueError("expirado")
            return self.lida

        with mock.patch.object(d, "ler", ler):
            self.assertEqual((7, "55:1"), laudo.escolher(self.contexto()))
        self.assertIn("log não lido", (self.pasta / "dossie/anteriores.txt").read_text(encoding="utf-8"))

    def test_compara_so_com_o_fim_dos_dois_ultimos_logs(self):
        vistas = ["51:1", "52:1", "53:1", "55:1"]
        falas = [
            dict(body=tentativas.recibo(tentativas.Tentativa(7, "", REDE, vez)), user={"login": recibo.BOT})
            for vez in vistas
        ]
        with mock.patch.object(d, "ler", lambda numero, vez: self.lida._replace(log="ab" + "x" * 29999 + numero[-1])):
            lido = laudo.logs_anteriores(falas, tentativas.Tentativa(7, "", REDE, "55:1"))
        fim = "x" * 29999
        self.assertEqual(f"## Execução 52:1\n\n{fim}2\n\n## Execução 53:1\n\n{fim}3\n", lido)

    def test_decisao_do_dono_nunca_e_investigada(self):
        for travada in (False, True):
            self.assertFalse(investigacao.pede(d.Diagnostico(d.DECISAO, "x", "y", travada)))

    def test_diagnostico_que_nunca_veio_acaba_no_chief(self):
        self.parar_em(da_pr=False)
        self.agora = AGORA + timedelta(hours=7)
        self.varrer()
        self.parou("o diagnóstico automático não respondeu")

    def test_falha_no_proprio_conserto_vai_ao_chief(self):
        self.api = Repo(False)
        self.api.marcas.append(investigacao.ETIQUETA)
        self.falhar()
        self.assertEqual({estado.BLOQUEIO, investigacao.ETIQUETA}, set(self.api.marcas))
        self.assertIn("é o próprio conserto", self.ultimo())
        self.assertIsNone(self.escolher())

    def test_conserto_que_ficou_em_andamento_nao_e_investigado(self):
        self.parar_em(da_pr=False)
        self.api.marcas.append(investigacao.ETIQUETA)
        self.assertIsNone(self.escolher())
        self.aplicar(FEITO)
        self.assertEqual([], self.api.issues)

    def test_pr_do_conserto_e_reconhecida_pela_issue_do_ramo(self):
        api = mock.Mock()
        parada = destravar.Parada(7, frozenset(), estado.ATIVA, HEAD, "agent/issue-100-1")
        for etiquetas, esperado in (([{"name": investigacao.ETIQUETA}], True), ([{"name": "x"}], False)):
            api.pedir.return_value = {"labels": etiquetas}
            self.assertIs(esperado, investigacao.e_conserto(api, parada))
        api.pedir.assert_called_with("GET", "issues/100")
        self.assertFalse(investigacao.e_conserto(api, parada._replace(ramo="outro")))


class Destinos(Caso):
    def test_conserto_direto_nasce_pronto_para_implementar(self):
        self.parar_em(da_pr=False)
        self.aplicar(FEITO)
        corpo = self.api.issues[0]["body"]
        for trecho in ("parada em #7", "python -m unittest", "KeyError: 'a'", "Faltou dizer", "check que barra"):
            self.assertIn(trecho, corpo)
        self.assertEqual("Ler a chave que falta", self.api.issues[0]["title"])
        self.assertEqual([investigacao.ETIQUETA, "agent:implement"], self.nomes())
        self.assertEqual([estado.BLOQUEIO], self.api.marcas)
        self.assertIn("O diagnóstico investigou a falha.", self.ultimo())
        self.assertIn("Conserto aberto em #100.", self.ultimo())
        self.assertIn("- Próxima ação: Quando o #100 entrar na main", self.ultimo())

    def test_trecho_do_log_nao_escapa_da_cerca(self):
        for trecho, cerca in (("sem til", "~~~~"), ("a\n~~~\nb", "~~~~"), ("a\n~~~~\nb", "~~~~~")):
            with self.subTest(trecho):
                corpo = investigacao.corpo(FEITO | {"trecho": trecho}, CHAVE, 7)
                self.assertIn(f"## Trecho do log\n\n{cerca}\n{trecho}\n{cerca}\n\n## Conserto", corpo)
                self.assertIn("Prova: linha 3", corpo)

    def test_problema_maior_leva_o_tamanho_e_vai_ao_chief(self):
        self.parar_em(da_pr=False)
        self.aplicar(MAIOR)
        self.assertIn("## Tamanho\n\nTrês módulos", self.api.issues[0]["body"])
        self.assertEqual([investigacao.ETIQUETA, estado.BLOQUEIO], self.nomes())
        self.assertIn("Problema maior aberto em #100.", self.ultimo())
        self.assertIn("- Próxima ação: Leia o #100 e planeje.", self.ultimo())

    def test_decisao_do_dono_vira_pergunta(self):
        self.parar_em(da_pr=False)
        self.aplicar(COM_DONO)
        self.assertEqual([estado.PESSOA], self.api.marcas)
        self.assertIn("Pode gastar?", self.ultimo())
        self.assertIn("#100", self.ultimo())

    def test_mesma_causa_nao_abre_dois_consertos(self):
        for chave, causa in ((CHAVE, "outra"), ("traceback: outro", "chave-ausente")):
            with self.subTest(causa=causa):
                self.parar_em(da_pr=False)
                marca = f"<!-- fabrica:conserto chave={quote(chave)} causa={causa} -->"
                self.api.nova(marca, [investigacao.ETIQUETA], "closed")
                self.aplicar(FEITO)
                self.assertEqual(1, len(self.api.issues))
                self.parou("já há o conserto #100")

    def test_conserto_alem_da_primeira_pagina_tambem_conta(self):
        api = Repo()
        for _ in range(100):
            api.nova("sem marca", [investigacao.ETIQUETA])
        api.nova(f"<!-- fabrica:conserto chave={quote(CHAVE)} causa=x -->", [investigacao.ETIQUETA])
        self.assertEqual(200, investigacao.ja_existe(api, CHAVE))
        self.assertIsNone(investigacao.ja_existe(api, "traceback: outro", "outra"))
        self.assertIsNone(investigacao.ja_existe(api, "desconhecida: x"))
        self.assertIn("- #200 `x`: t", investigacao.lista(api))
        self.assertEqual("Nenhum conserto aberto até agora.", investigacao.lista(Repo()))

    def test_chave_ja_consertada_nem_gasta_diagnostico(self):
        self.parar_em(da_pr=False)
        marca = f"<!-- fabrica:conserto chave={quote(CHAVE)} causa=x -->"
        self.api.nova(marca, [investigacao.ETIQUETA])
        self.assertIsNone(self.escolher())
        self.parou("já há o conserto #100")

    def test_chave_generica_nao_junta_causas_diferentes(self):
        self.achado = DESCONHECIDA
        self.parar_em(da_pr=False)
        self.api.nova("<!-- fabrica:conserto chave= causa=x -->", [investigacao.ETIQUETA])
        self.assertEqual((7, "55:1"), self.escolher())

    def test_investigacao_nao_pede_repeticao(self):
        self.parar_em(da_pr=False)
        self.aplicar(COMUM | {"destino": "retomar"})
        self.parou("não repete")

    def test_sem_reproduzir_conta_o_que_tentou(self):
        self.parar_em(da_pr=False)
        self.aplicar(COMUM | {"destino": "parar", "prova": "Tentei o teste x."})
        self.parou("Tentei o teste x.")
        self.assertEqual([], self.api.issues)

    def test_falha_ja_corrigida_na_main_nao_encerra_o_pedido(self):
        for da_pr in (False, True):
            with self.subTest(da_pr=da_pr):
                self.parar_em(da_pr)
                self.aplicar(RESOLVIDO, {"prova": "Já resolvido na main."})
                self.parou("Já resolvido na main.")
                self.assertIn("libere esta parada", self.ultimo())
                self.assertNotIn("feche a issue", self.ultimo())

    def test_primeira_vez_sem_commit_nao_abre_conserto(self):
        self.achado = d.Diagnostico(d.SEM_COMMIT, "sem-commit", "x")
        self.parar_em(da_pr=False)
        self.aplicar(FEITO)
        self.assertEqual([], self.api.issues)
        self.assertEqual([estado.BLOQUEIO], self.api.marcas)


class Formato(Caso):
    def ler(self, dito):
        arquivo = self.pasta / "laudo.json"
        arquivo.write_text(laudo.json.dumps(dito), encoding="utf-8")
        return laudo.ler_laudo(Path(arquivo))

    def test_aceita_os_destinos_com_seus_campos(self):
        for dito in (FEITO, MAIOR, COM_DONO):
            self.assertEqual(dito, self.ler(dito))

    def test_recusa_o_que_saiu_do_formato(self):
        for dito in (
            FEITO | {"destinos": []},
            FEITO | {"destinos": ["outro"]},
            FEITO | {"destinos": "conserto"},
            FEITO | {"destinos": ["dono"]} | PERGUNTA,
            FEITO | {"chave": "Com Espaço"},
            FEITO | {"titulo": "a\nb"},
            FEITO | {"trecho": "erro em /home/runner/x"},
            FEITO | {"tamanho": "grande"},
            {k: v for k, v in MAIOR.items() if k != "tamanho"},
            {k: v for k, v in COM_DONO.items() if k != "pergunta"},
            {k: v for k, v in FEITO.items() if k != "comando"},
        ):
            with self.subTest(str(dito)[-60:]):
                self.assertIsNone(self.ler(dito))


class Principal(Caso):
    def vigiar(self, achado=NA_MAIN, conclusao="failure", execucao=90):
        self.api.runs = [dict(id=execucao, run_attempt=1, conclusion=conclusao)]
        with mock.patch.object(d, "ler", lambda *a: "lida"), mock.patch.object(d, "diagnosticar", lambda _: achado):
            return principal_quebrada.vigiar(self.contexto())

    def test_teste_quebrado_na_main_vira_parada_a_investigar_uma_vez(self):
        self.api = Repo()
        self.assertEqual(100, self.vigiar())
        self.assertEqual([principal_quebrada.ETIQUETA, estado.ATIVA], self.nomes())
        recibos = tentativas.recibos(100, self.api.todas("issues/100/comments"))
        self.assertEqual(("90:1", True), (recibos[0].execucao, recibos[0].achado.travada))
        self.assertIsNone(self.vigiar())
        self.api.issues[0]["state"] = "closed"
        self.assertIsNone(self.vigiar())

    def test_main_verde_outra_falha_ou_conserto_aberto_nao_registram(self):
        self.api = Repo()
        self.assertIsNone(self.vigiar(conclusao="success"))
        self.assertIsNone(self.vigiar(DESCONHECIDA))
        self.api.nova(f"<!-- fabrica:conserto chave={quote(NA_MAIN.chave)} causa=x -->", [investigacao.ETIQUETA])
        self.assertIsNone(self.vigiar())
        self.assertEqual(1, len(self.api.issues))

    def test_parada_aberta_cobre_a_mesma_chave_e_so_ela(self):
        self.api = Repo()
        self.assertEqual(100, self.vigiar())
        for execucao in (89, 91):
            self.assertIsNone(self.vigiar(execucao=execucao))
        for teste in ("scripts.test_a.T", "scripts.test_z.T"):
            outra = NA_MAIN._replace(chave=f"teste-na-principal: {teste}")
            self.assertIsNotNone(self.vigiar(outra, execucao=92 + len(self.api.issues)))

    def test_parada_fechada_nao_cala_a_mesma_chave_em_outra_execucao(self):
        self.api = Repo()
        self.assertEqual(100, self.vigiar())
        self.api.issues[0]["state"] = "closed"
        self.assertEqual(101, self.vigiar(execucao=91))

    def test_a_varredura_confere_a_main_antes_de_escolher(self):
        self.api = Repo()
        passos = mock.Mock()
        passos.main.side_effect = [None, ValueError("fora do ar")]
        passos.escolha.return_value = None
        self.enterContext(mock.patch.object(laudo, "do_ambiente", lambda _: self.contexto()))
        self.enterContext(mock.patch.object(principal_quebrada, "vigiar", passos.main))
        self.enterContext(mock.patch.object(laudo, "escolher", passos.escolha))
        for _ in range(2):
            laudo.main("escolher", {"FABRICA_DESTRAVA": "ligada"})
        self.assertEqual(["main", "escolha"] * 2, [chamada[0] for chamada in passos.mock_calls])

    def test_parada_que_ficou_sem_recibo_recebe_um_na_proxima_varredura(self):
        self.api = Repo()
        self.api.recusar = "100/comments"
        with self.assertRaises(ErroDoGitHub):
            self.vigiar()
        self.api.recusar = ""
        for _ in range(2):
            self.assertIsNone(self.vigiar())
            self.assertEqual(1, len(tentativas.recibos(100, self.api.todas("issues/100/comments"))))
        self.assertEqual(1, len(self.api.issues))
        self.api.issues[0].update(state="closed", comments=0)
        self.assertIsNone(self.vigiar())
        self.assertEqual(1, len(self.api.comentarios))

    def test_teste_que_quebra_de_novo_depois_do_conserto_chega_ao_chief(self):
        self.api = Repo()
        marca = f"<!-- fabrica:conserto chave={quote(NA_MAIN.chave)} causa=x -->"
        self.api.nova(marca, [investigacao.ETIQUETA], "closed")
        self.assertEqual(101, self.vigiar())
        self.assertEqual(100, investigacao.ja_existe(self.api, NA_MAIN.chave))


if __name__ == "__main__":
    main()
