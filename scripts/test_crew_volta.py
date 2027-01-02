import http.client
import re
import socket
import threading
import unittest
import urllib.parse
from unittest import mock

from scripts.test_crew import CrewCase
from scripts.test_crew_decisoes import DecisoesCase

REPO = "dono/repo"
DONO = dict(login="dono", id=1)
ROBO = dict(login="github-actions[bot]", id=41898282)
ESTRANHO = dict(login="estranho", id=9)
SELO = "a" * 64


class GitHubSimulado:
    repositorio = REPO

    def __init__(self):
        self.issues, self.comentarios, self.prs, self.fechadas_por = {}, {}, {}, {}
        self.citadas, self.depende = {}, {}

    def pedir(self, metodo, caminho, corpo=None):
        assert metodo == "GET", "o painel não escreve no GitHub"
        if caminho.startswith("pulls/"):
            return self.prs[int(caminho.split("/")[1])]
        if caminho.startswith("issues/"):
            return self.issues[int(caminho.split("/")[1])]
        login = caminho.split("/")[1]
        pessoa = next(p for p in (DONO, ROBO, ESTRANHO) if p["login"] == login)
        return dict(permission="read" if pessoa is ESTRANHO else "write", user=pessoa)

    def todas(self, caminho):
        numero = int(caminho.split("/")[1])
        if caminho.endswith("/dependencies/blocked_by"):
            return [self.issues[n] for n in self.depende.get(numero, [])]
        if not caminho.endswith("/timeline"):
            return self.comentarios.get(numero, [])
        rota = "https://api.github.com/repos/%s/pulls/%d"
        citadas = [dict(number=n, pull_request=dict(url=rota % (REPO, n))) for n in self.citadas.get(numero, [])]
        return [dict(event="cross-referenced", source=dict(issue=i)) for i in citadas]

    def graphql(self, consulta, variaveis):
        assert consulta.lstrip().startswith("query"), "o painel não escreve no GitHub"
        if "issues(first:100" in consulta:
            return self.lista_de_issues(int(variaveis["depois"] or 0))
        pr = self.fechadas_por.get(variaveis["numero"])
        casa = dict(nameWithOwner=REPO)
        fecha = pr and dict(
            number=pr,
            repository=casa,
            closingIssuesReferences=dict(nodes=[dict(number=variaveis["numero"], repository=casa)]),
        )
        evento = dict(createdAt="2026-03-01T10:00:01Z", closer=fecha)
        return dict(repository=dict(issue=dict(timelineItems=dict(nodes=[evento]))))

    def lista_de_issues(self, inicio):
        itens = sorted(self.issues.values(), key=lambda i: i["number"], reverse=True)
        nos = []
        for item in itens[inicio : inicio + 2]:
            login = item["user"]["login"]
            tipo = "Bot" if login.endswith("[bot]") else "User"
            autor = dict(__typename=tipo, login=login.removesuffix("[bot]"), databaseId=item["user"]["id"])
            razao = item.get("state_reason")
            nos.append(
                dict(
                    number=item["number"],
                    title=item["title"],
                    body=item["body"],
                    state=item["state"].upper(),
                    stateReason=razao and razao.upper(),
                    closedAt=item.get("closed_at"),
                    author=autor,
                    labels=dict(nodes=[dict(name=nome) for nome in item.get("etiquetas", [])]),
                )
            )
        pagina = dict(hasNextPage=inicio + 2 < len(itens), endCursor=str(inicio + 2))
        return dict(repository=dict(issues=dict(pageInfo=pagina, nodes=nos)))

    def spec(self, numero, titulo, quando="2026-01-01T00:00:00Z", selo=SELO):
        self.issues[numero] = dict(number=numero, title=titulo, body="", state="open", user=DONO)
        self.comentarios[numero] = [dict(body="Confirmo a spec " + selo, user=DONO, created_at=quando)]

    def tarefa(self, numero, spec, indice, titulo, **campos):
        self.issues[numero] = dict(
            number=numero,
            title="#%d · %d: %s" % (spec, indice, titulo),
            body="<!-- tarefa-da-spec:%d:%s:%d -->" % (spec, SELO, indice),
            state="open",
            user=campos.get("autor", ROBO),
        )

    def parar(self, numero, *etiquetas):
        self.issues[numero]["etiquetas"] = list(etiquetas)

    def pr_aberta(self, numero, *etiquetas):
        pedido, casa = numero + 2000, dict(full_name=REPO)
        self.prs[pedido] = dict(
            number=pedido,
            state="open",
            body="Built unattended by [this run](https://github.com/%s/actions/runs/99)." % REPO,
            head=dict(ref="agent/issue-%d-99" % numero, sha="b" * 40, repo=casa),
            base=dict(ref="main", repo=casa),
            user=ROBO,
            labels=[dict(name=nome) for nome in etiquetas],
        )
        self.citadas[numero] = [pedido]
        return pedido

    def estado_da_pr(self, pedido, motivo, quem, head="b" * 40):
        corpo = "<!-- fabrica:parada-da-pr -->\n**Estado da PR** · `%s`\n\n- Motivo: %s\n- Quem resolve: %s"
        self.comentarios[pedido] = [dict(body=corpo % (head, motivo, quem), user=ROBO)]

    def recibo(self, numero, causa, autor=ROBO):
        marca = "<!-- fabrica:tentativa head= causa=%s chave=x travada=nao execucao=1:1 -->"
        self.comentarios[numero] = [dict(body=marca % urllib.parse.quote(causa), user=autor)]

    def fim(self, spec, numeros, selo=SELO):
        texto = "<!-- tarefas-prontas:%s -->\nTarefas: %s." % (selo, ", ".join("#%d" % n for n in numeros))
        self.comentarios[spec].append(dict(body=texto, user=ROBO, created_at="2026-01-02T00:00:00Z"))

    def entregar(self, numero, muda=None, abre="\n## Summary\n\nTestar: /volta\n", **pr):
        self.issues[numero].update(state="closed", state_reason="completed", closed_at="2026-03-01T10:00:00Z")
        pedido = numero + 1000
        cartao = "## Para decidir\n\n- **Muda:** %s\n- **Muda o resto:** não\n\n" % muda if muda else ""
        lado = dict(ref="main", repo=dict(full_name=REPO))
        corpo = "%sCloses #%d\n%s" % (cartao, numero, abre)
        dados = dict(number=pedido, body=corpo, merged_at="2026-03-01", base=lado, head=lado)
        self.prs[pedido] = dict(dados, **pr)
        self.fechadas_por[numero] = pedido

    def entregar_com_refs(self, numero, muda, **pr):
        self.entregar(numero)
        pedido = self.fechadas_por.pop(numero)
        casa = dict(full_name=REPO)
        corpo = "## Para decidir\n\n- **Muda:** %s\n\nRefs #%d\n\n" % (muda, numero)
        corpo += "Built unattended by [this run](https://github.com/%s/actions/runs/99)." % REPO
        corpo += "\n\n## Summary\n\nTestar: /volta\n"
        self.prs[pedido].update(dict(body=corpo, head=dict(ref="agent/issue-%d-99" % numero, repo=casa)), **pr)
        self.citadas[numero] = [pedido]


class VoltaCase(DecisoesCase):
    def setUp(self):
        super().setUp()
        self.gh = GitHubSimulado()
        self.volta = self.crew.module("crew_volta")
        conexao = mock.patch.object(self.volta, "conectar", lambda: self.gh)
        conexao.start()
        self.addCleanup(conexao.stop)
        with socket.socket() as livre:
            livre.bind(("127.0.0.1", 0))
            self.porta = livre.getsockname()[1]
        self.casa = "http://127.0.0.1:%d" % self.porta
        servidor = self.crew.module("crew_decisoes_servidor").montar(self.porta, [self.casa])
        threading.Thread(target=servidor.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(servidor.server_close)
        self.addCleanup(servidor.shutdown)

    def abrir(self, caminho="/volta", host=None):
        conexao = http.client.HTTPConnection("127.0.0.1", self.porta, timeout=5)
        self.addCleanup(conexao.close)
        conexao.request("GET", caminho, headers={"Host": host} if host else {})
        resposta = conexao.getresponse()
        return resposta.status, resposta.getheader("Content-Type"), resposta.read().decode("utf-8")

    def painel(self):
        self.volta.atualizar()
        status, tipo, corpo = self.abrir()
        self.assertEqual((status, tipo), (200, "text/html; charset=utf-8"))
        return corpo

    def pedido(self):
        self.gh.spec(7, "Spec: painel da volta")
        self.gh.tarefa(11, 7, 1, "Servidor que se atualiza")
        self.gh.tarefa(12, 7, 2, "Painel com o resultado")
        self.gh.fim(7, [11, 12])


class Painel(VoltaCase):
    def test_tudo_pronto_vem_antes_do_numero_que_leva_a_lista(self):
        self.pedido()
        self.gh.entregar(11, muda="a página se atualiza sozinha")
        self.gh.entregar(12)
        corpo = self.painel()
        self.assertTrue(corpo.startswith("<!doctype html>"))
        self.assertTrue(corpo.endswith("</p>\n</main>\n</body>\n</html>\n"))
        frase = corpo.index("<h1>Tudo ficou pronto.</h1>")
        numero = corpo.index('href="#pronto"><b>2</b> entregas para testar</a>')
        self.assertLess(frase, numero)
        self.assertLess(numero, corpo.index('id="pronto"'))
        self.assertIn("<b>a página se atualiza sozinha</b>", corpo)
        self.assertIn("<b>Painel com o resultado</b>", corpo)
        self.assertIn(">painel da volta<", corpo)
        na_tela = re.sub(r"<[^>]*>", " ", corpo)
        self.assertNotIn("1011", na_tela)
        self.assertNotIn("#11", corpo)

    def test_entrega_sem_volta_diz_como_desfazer_e_as_outras_nao(self):
        self.pedido()
        self.gh.entregar(11, body="Closes #11\n\nDoor: one-way\nDesfazer: ligar <de novo>.\n")
        self.gh.entregar(12)
        corpo = self.painel()
        aviso = '<p class="aviso-entrada">Entrou sem volta. Como desfazer: ligar &lt;de novo&gt;.</p>'
        self.assertIn(aviso, corpo)
        self.assertEqual(1, corpo.count("aviso-entrada"))

    def test_entrega_sem_volta_que_da_para_abrir_tambem_diz_como_desfazer(self):
        self.pedido()
        corpo_da_pr = "Closes #11\n\nDoor: one-way\nDesfazer: ligar <de novo>.\n\n## Summary\n\nTestar: /volta\n"
        self.gh.entregar(11, body=corpo_da_pr)
        self.gh.entregar(12)
        pronto = self.painel().split('id="pronto"')[1].split("</section>")[0]
        aviso = '<p class="aviso-entrada">Entrou sem volta. Como desfazer: ligar &lt;de novo&gt;.</p>'
        self.assertIn("<b>Servidor que se atualiza</b>%s<a" % aviso, pronto)
        self.assertEqual(1, pronto.count("aviso-entrada"))

    def test_issue_fechada_a_mao_nao_conta_nem_deixa_dizer_tudo(self):
        self.pedido()
        self.gh.entregar(11)
        self.gh.issues[12].update(state="closed", state_reason="completed", closed_at="2026-03-01T10:00:00Z")
        corpo = self.painel()
        self.assertIn("<b>1</b> entrega para testar", corpo)
        self.assertNotIn("Tudo ficou pronto", corpo)
        self.assertNotIn("Painel com o resultado", corpo.split('id="aberto"')[0])
        self.assertIn('href="#aberto"><b>1</b> sem terminar</a>', corpo)
        aberto = corpo.split('id="aberto"')[1]
        self.assertIn("Painel com o resultado", aberto)
        self.assertIn("Foi fechada sem a mudança entrar na versão principal.", aberto)

    def test_entrega_da_fabrica_com_refs_conta_depois_de_concluida(self):
        self.pedido()
        self.gh.entregar(11)
        self.gh.entregar_com_refs(12, "o painel abre no celular")
        corpo = self.painel()
        self.assertIn("<h1>Tudo ficou pronto.</h1>", corpo)
        self.assertIn("<b>o painel abre no celular</b>", corpo)
        self.gh.issues[12].update(state="open", state_reason=None)
        self.assertIn("<b>1</b> entrega para testar", self.painel())
        self.gh.entregar_com_refs(12, "o painel abre no celular", merged_at=None)
        self.assertIn("<b>1</b> entrega para testar", self.painel())

    def test_a_frase_separa_parte_pronta_de_nada_pronto(self):
        self.pedido()
        self.assertIn("<h1>Nada do pedido ficou pronto ainda.</h1>", self.painel())
        self.gh.entregar(11)
        self.assertIn("<h1>Parte do pedido já ficou pronta.</h1>", self.painel())

    def test_pr_fora_da_main_aberta_ou_tarefa_descartada_nao_conta(self):
        self.pedido()
        self.gh.entregar(11, merged_at=None)
        self.gh.entregar(12, base=dict(ref="outro", repo=dict(full_name=REPO)))
        self.assertIn("<b>0</b> entregas para testar", self.painel())
        self.gh.entregar(11)
        self.gh.entregar(12)
        self.gh.issues[12]["state_reason"] = "not_planned"
        self.assertNotIn("Tudo ficou pronto", self.painel())

    def test_divisao_pela_metade_nao_deixa_dizer_tudo(self):
        self.gh.spec(7, "Spec: painel")
        self.gh.tarefa(11, 7, 1, "Só a primeira")
        self.gh.entregar(11)
        self.assertNotIn("Tudo ficou pronto", self.painel())
        self.gh.fim(7, [11, 12])
        self.assertNotIn("Tudo ficou pronto", self.painel())

    def test_mostra_a_spec_confirmada_mais_recente_que_tem_tarefas(self):
        self.gh.spec(5, "Spec: pedido antigo", quando="2026-01-01T00:00:00Z")
        self.gh.tarefa(6, 5, 1, "antiga")
        self.gh.spec(7, "Spec: pedido novo", quando="2026-02-01T00:00:00Z")
        self.gh.tarefa(8, 7, 1, "nova")
        self.gh.spec(9, "Spec: sem tarefa", quando="2026-03-01T00:00:00Z")
        self.gh.spec(20, "Spec: sem sim do dono", quando="2026-04-01T00:00:00Z")
        self.gh.comentarios[20][0]["user"] = ESTRANHO
        self.gh.tarefa(21, 20, 1, "sem sim")
        corpo = self.painel()
        self.assertIn("pedido novo", corpo)
        for outro in ("pedido antigo", "sem tarefa", "sem sim do dono"):
            self.assertNotIn(outro, corpo)

    def test_tarefa_forjada_por_quem_nao_escreve_e_ignorada(self):
        self.gh.spec(7, "Spec: forjado")
        self.gh.tarefa(11, 7, 1, "falsa", autor=ESTRANHO)
        self.assertIn("Não há pedido em andamento.", self.painel())

    def test_sem_spec_com_tarefa_diz_que_nao_ha_pedido(self):
        self.assertIn("<h1>Não há pedido em andamento.</h1>", self.painel())

    def test_html_da_pr_e_do_titulo_aparece_como_texto(self):
        self.gh.spec(7, "Spec: <b>título</b>")
        self.gh.tarefa(11, 7, 1, "x")
        self.gh.entregar(11, muda='<img src=x onerror="alert(1)">')
        corpo = self.painel()
        self.assertNotIn("<img", corpo)
        self.assertNotIn("<b>título", corpo)
        self.assertIn("&lt;img src=x onerror=&quot;alert(1)&quot;&gt;", corpo)


class Leitura(VoltaCase):
    def test_abrir_nunca_espera_o_github(self):
        def nunca():
            raise AssertionError("abrir a página falou com o GitHub")

        with mock.patch.object(self.volta, "conectar", nunca):
            status, _, corpo = self.abrir()
        self.assertEqual(status, 200)
        self.assertIn("Ainda não li o GitHub.", corpo)

    def test_falha_guarda_a_ultima_leitura_boa_com_a_hora(self):
        self.pedido()
        self.gh.entregar(11)
        antes = self.painel()
        self.assertRegex(antes, r"Lido do GitHub em \d\d/\d\d às \d\d:\d\d\.")
        parar = threading.Event()

        def cai():
            parar.set()
            raise OSError("caiu")

        with mock.patch.object(self.volta, "conectar", cai), mock.patch("sys.stderr") as erro:
            self.volta.girar(parar)
        self.assertIn("caiu", str(erro.write.call_args))
        depois = self.abrir()[2]
        self.assertIn(antes[antes.index('<p class="lido">') :], depois)
        self.assertIn("<b>Servidor que se atualiza</b>", depois)

    def test_le_em_segundo_plano(self):
        self.pedido()
        parar, leu = threading.Event(), threading.Event()
        real = self.volta.atualizar

        def avisar():
            real()
            leu.set()

        with mock.patch.object(self.volta, "atualizar", avisar):
            fio = self.volta.ligar(parar)
            self.assertTrue(fio.daemon, "a leitura não pode segurar a saída do servidor")
            self.assertTrue(leu.wait(5))
            parar.set()
            fio.join(5)
        self.assertIn("painel da volta", self.abrir()[2])

    def test_sem_endereco_do_github_nao_le(self):
        with mock.patch.object(self.volta, "conectar", lambda: None):
            self.volta.atualizar()
        self.assertIn("Não consegui ler o GitHub.", self.abrir()[2])

    def test_confere_o_endereco_e_usa_o_estilo_da_casa(self):
        self.assertEqual(self.abrir(host="outro.teste")[0], 403)
        corpo = self.abrir()[2]
        for folha in ("/estilo.css", "/volta.css"):
            self.assertIn('href="%s"' % folha, corpo)
            self.assertEqual(self.abrir(folha)[:2], (200, "text/css; charset=utf-8"))


class Servindo(DecisoesCase):
    def test_servir_liga_a_leitura_e_a_desliga_ao_sair(self):
        porteiro, volta = self.crew.module("crew_decisoes_servidor"), self.crew.module("crew_volta")
        ligados = []
        destrava = self.crew.module("crew_destrava")
        ligar = destrava.ligar

        def acompanhar(*args):
            fio = ligar(*args)
            self.addCleanup(lambda: self.assertFalse(fio.is_alive()))
            self.addCleanup(fio.join, 5)
            return fio

        with (
            mock.patch.object(destrava, "ligar", acompanhar),
            mock.patch.object(volta, "conectar", return_value=None),
            mock.patch.object(porteiro, "montar"),
            mock.patch.object(porteiro, "sair_na_troca"),
            mock.patch.object(porteiro, "girar"),
            mock.patch.object(volta, "ligar", ligados.append),
        ):
            porteiro.servir(0, ["https://maquina.teste"])
        self.assertTrue(ligados[0].is_set())


class Conexao(CrewCase):
    def test_o_repo_vem_do_origin_do_clone(self):
        volta = self.crew.module("crew_volta")

        def saida(texto):
            return mock.patch.object(volta.subprocess, "run", return_value=mock.Mock(stdout=texto))

        with mock.patch.dict(volta.os.environ, GITHUB_TOKEN="x"):
            with saida("git@github.com:dono/repo.git\n"):
                self.assertEqual(volta.conectar().repositorio, "dono/repo")
            with saida("/um/caminho/local\n"):
                self.assertIsNone(volta.conectar())


if __name__ == "__main__":
    unittest.main()
