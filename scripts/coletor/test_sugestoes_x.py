import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import agy_contas
from scripts.coletor import rascunhos_x, sugestoes_x, sugestoes_x_checks, test_leitor_vps
from scripts.video.escrita import neon

FONTE = "https://x.com/fromvinicius/status/90"

LONGO = (
    "The first run took nine minutes on my laptop. I moved the parser out of the loop and kept the same input\n\n"
    "Now your build ends in two. The only thing I lost was a progress bar. Nobody on the team had looked at it since May. "
    "It froze last Friday and we all kept working."
)


def sugestao(tipo, texto="My fixture kept the original count", **mudancas):
    return {"n": 0, "tipo": tipo, "fonte": FONTE, "motivo": "Medi a contagem no meu teste", "texto": texto} | mudancas


def resposta(*itens):
    return json.dumps({"sugestoes": itens})


def parecer(chave, **mudancas):
    return {"chave": chave, "texto": True, "voz": True, "contribuicao": True} | mudancas


class SoNeon(test_leitor_vps.Base):
    def setUp(self):
        super().setUp()
        self.agora = test_leitor_vps.AGORA
        self.coleta = self.persona / "robo-coleta"
        self.coleta.mkdir(exist_ok=True)
        bruto = self.persona / "bruto"
        bruto.mkdir()
        novo = dict(
            id="x-robo:marcados:1",
            secao="marcados",
            fonte="x-robo",
            autor="perfil_teste",
            texto="cache medido",
            data=self.agora.isoformat(),
            visto_em=self.agora.isoformat(),
            link="https://x.com/perfil_teste/status/1",
        )
        self.meus = self.coleta / "meus-posts.jsonl"
        anterior = dict(id="90", fonte="x-meu", link=FONTE, data=self.agora.isoformat(), texto="Prova do cache")
        (bruto / "x-robo.jsonl").write_text(json.dumps(novo) + "\n", encoding="utf-8")
        self.meus.write_text(json.dumps(anterior) + "\n", encoding="utf-8")

    def test_persiste_so_texto_com_tres_checks_positivos_e_fonte_propria(self):
        escritor = resposta(sugestao("reply"), sugestao("quote"), sugestao("ideia", "Qual foi a contagem?"))
        revisor = json.dumps({"pareceres": [parecer(0), parecer(1, voz=False), parecer(2, contribuicao=False)]})
        with (
            mock.patch.object(agy_contas, "espera", return_value=None),
            mock.patch.object(neon, "perguntar", side_effect=[escritor, revisor]) as chamado,
        ):
            self.assertEqual(rascunhos_x.rascunhar(self.persona, self.agora), 1)
        self.assertEqual(
            [(c.args[0], c.args[2]) for c in chamado.call_args_list],
            [(neon.MODELO, "escritor"), (neon.MODELO, "revisor")],
        )
        self.assertTrue(all("não obriga a terminar em pergunta" in c.args[1] for c in chamado.call_args_list))
        [cartao] = json.loads((self.coleta / "rascunhos/2026-12-27.json").read_text())["sininho"]
        self.assertEqual(cartao["reply"], "My fixture kept the original count")
        self.assertEqual(cartao["quote"], "")
        self.assertEqual(
            cartao["contribuicao"], {"tipo": "reply", "motivo": "Medi a contagem no meu teste", "fonte": FONTE}
        )
        self.assertEqual(cartao["modelo"], neon.MODELO)
        self.assertFalse((self.coleta / "ideias-do-sininho.jsonl").exists())
        self.modelo.assert_not_called()

    def test_sem_cota_antes_do_escritor_nem_neon_nem_fallback(self):
        with (
            mock.patch.object(agy_contas, "espera", return_value=12345),
            mock.patch.object(neon, "perguntar") as chamado,
        ):
            with self.assertRaises(neon.SemCotaAgora):
                rascunhos_x.rascunhar(self.persona, self.agora)
        chamado.assert_not_called()
        self.modelo.assert_not_called()
        self.assertFalse((self.coleta / "rascunhos").exists())

    def test_cota_acaba_entre_escritor_e_revisor_nao_guarda_nada(self):
        respostas = [resposta(sugestao("ideia")), json.dumps({"pareceres": [parecer(0)]})]
        with (
            mock.patch.object(agy_contas, "espera", side_effect=[None, 12345]),
            mock.patch.object(neon, "perguntar", side_effect=respostas) as chamado,
        ):
            with self.assertRaises(neon.SemCotaAgora):
                rascunhos_x.rascunhar(self.persona, self.agora)
        chamado.assert_called_once()
        self.modelo.assert_not_called()
        self.assertFalse((self.coleta / "rascunhos").exists())
        self.assertFalse((self.coleta / "ideias-do-sininho.jsonl").exists())

    def test_so_com_post_proprio_cortado_nao_chama_neon_nem_gasta_a_tentativa(self):
        cortado = json.loads(self.meus.read_text(encoding="utf-8")) | {"texto_inteiro": False}
        self.meus.write_text(json.dumps(cortado) + "\n", encoding="utf-8")
        with mock.patch.object(neon, "perguntar") as chamado:
            self.assertEqual(rascunhos_x.rascunhar(self.persona, self.agora), 0)
        chamado.assert_not_called()
        self.assertFalse((self.coleta / "rascunhos").exists())

    def aprovar_reply_e_quote_em_dois_posts_com_replies(self, ja_feitos):
        bruto = self.persona / "bruto/x-robo.jsonl"
        um = json.loads(bruto.read_text(encoding="utf-8"))
        dois = um | {"id": "x-robo:marcados:2", "autor": "outro_teste", "link": "https://x.com/outro_teste/status/2"}
        bruto.write_text(json.dumps(um) + "\n" + json.dumps(dois) + "\n", encoding="utf-8")
        dia = self.coleta / "rascunhos/2026-12-27.json"
        dia.parent.mkdir()
        antigos = [{"id": str(n), "reply": "feito", "quote": ""} for n in range(100, 100 + ja_feitos)]
        dia.write_text(json.dumps({"sininho": antigos, "tentados": []}), encoding="utf-8")
        escritor = resposta(*(sugestao(tipo, n=n) for n in (0, 1) for tipo in ("reply", "quote")))
        revisor = json.dumps({"pareceres": [parecer(n) for n in range(4)]})
        rascunhos_x.rascunhar(self.persona, self.agora, mock.Mock(side_effect=[escritor, revisor]))
        novos = json.loads(dia.read_text(encoding="utf-8"))["sininho"][ja_feitos:]
        return [(bool(i["reply"]), bool(i["quote"])) for i in novos]

    def test_ultima_vaga_de_reply_do_dia_vai_so_para_o_primeiro_post(self):
        self.assertEqual(self.aprovar_reply_e_quote_em_dois_posts_com_replies(9), [(True, True), (False, True)])

    def test_dia_que_ja_passou_do_teto_de_reply_nao_ganha_mais_um(self):
        self.assertEqual(self.aprovar_reply_e_quote_em_dois_posts_com_replies(11), [(False, True), (False, True)])


class MaterialEnviado(unittest.TestCase):
    def setUp(self):
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.pasta = Path(temporaria.name)

    def pedidos(self, proprios=(), novos=(), respostas=('{"sugestoes": []}',)):
        base = {"id": "1", "fonte": "x-meu", "data": "2026-12-27T09:00:00+00:00", "link": FONTE, "texto": "Medi"}
        linhas = [json.dumps(base | p) + "\n" for p in proprios]
        (self.pasta / "meus-posts.jsonl").write_text("".join(linhas), encoding="utf-8")
        chamar = mock.Mock(side_effect=respostas)
        escrito = sugestoes_x.escrever(sugestoes_x.material(self.pasta, list(novos)), chamar)
        if escrito["propostas"]:
            sugestoes_x.revisar(escrito, chamar)
        return [c.args[1] for c in chamar.call_args_list]

    def dados(self, **material):
        [pedido] = self.pedidos(**material)
        return json.loads(pedido[pedido.index('{"voz"') :])

    def proprias(self, *proprios):
        return self.dados(proprios=proprios)["fontes_proprias"]

    def post(self, **campos):
        return self.dados(novos=[{"texto": "cache"} | campos])["posts"][0]

    def test_so_post_do_dono_completo_e_sem_repost_vira_fonte(self):
        for troca in ({}, {"texto_inteiro": True}, {"texto_inteiro": None}, {"texto_inteiro": 0}):
            with self.subTest(entra=troca):
                self.assertEqual(self.proprias(troca), {FONTE: "Medi"})
        recusados = (
            {"fonte": "whatsapp"},
            {"fonte": "x-robo"},
            {"repost": True},
            {"texto_inteiro": False},
            {"link": "https://x.com/perfil_teste/status/90"},
            {"link": None},
            {"texto": "  "},
        )
        for troca in recusados:
            with self.subTest(fica_fora=troca):
                self.assertEqual(self.proprias(troca), {})

    def test_leva_os_doze_posts_proprios_mais_recentes(self):
        links = [f"{FONTE}{n:02}" for n in range(14)]
        self.assertEqual(list(self.proprias(*({"link": link} for link in links))), links[:1:-1])

    def test_post_proprio_vai_ate_600_letras(self):
        self.assertEqual(self.proprias({"texto": "a" * 600 + "bc"}), {FONTE: "a" * 600})

    def test_post_alheio_vai_ate_600_letras_e_o_citado_ate_400(self):
        post = self.post(texto="a" * 600 + "bc", citado={"texto": "d" * 400 + "ef"})
        self.assertEqual((post["texto"], post["citado"]), ("a" * 600, "d" * 400))
        for vazio in (None, {}, {"texto": None}):
            with self.subTest(citado=vazio):
                self.assertEqual(self.post(citado=vazio)["citado"], "")

    def test_marca_como_cortado_so_o_que_passou_de_600_ou_ja_veio_incompleto(self):
        casos = (
            ({}, False),
            ({"texto_inteiro": True}, False),
            ({"texto_inteiro": None}, False),
            ({"texto_inteiro": 0}, False),
            ({"texto_inteiro": False}, True),
            ({"texto": "a" * 600}, False),
            ({"texto": "a" * 601}, True),
            ({"texto": "a" * 602}, True),
        )
        for campos, cortado in casos:
            with self.subTest(campos=campos):
                self.assertIs(self.post(**campos)["cortado"], cortado)

    def test_escritor_e_revisor_leem_acento_e_emoji_como_no_post(self):
        respostas = [resposta(sugestao("reply")), json.dumps({"pareceres": [parecer(0)]})]
        pedidos = self.pedidos([{"texto": "Medição própria"}], [{"texto": "atenção 🚀"}], respostas)
        self.assertEqual(len(pedidos), 2)
        for pedido in pedidos:
            self.assertIn("Medição própria", pedido)
            self.assertIn("atenção 🚀", pedido)


class RegrasDeTexto(unittest.TestCase):
    def aceitas(self, *fichas, n_posts=1):
        return sugestoes_x_checks.candidatos(resposta(*fichas), n_posts, {FONTE: "Uma medição"})

    def test_texto_tem_de_3_a_240_letras_sem_contar_as_bordas(self):
        for tamanho, passa in ((2, False), (3, True), (4, True), (240, True), (241, False), (242, False)):
            with self.subTest(tamanho=tamanho):
                texto = LONGO[: tamanho - 1] + "e"
                self.assertEqual(len(texto), tamanho)
                esperado = [sugestao("reply", texto)] if passa else []
                self.assertEqual(self.aceitas(sugestao("reply", f" {texto} ")), esperado)

    def test_motivo_tem_de_1_a_120_letras_depois_de_juntar_os_espacos(self):
        for tamanho, passa in ((0, False), (1, True), (2, True), (120, True), (121, False), (122, False)):
            with self.subTest(tamanho=tamanho):
                motivo = "m" * tamanho
                esperado = [sugestao("reply", motivo=motivo)] if passa else []
                self.assertEqual(self.aceitas(sugestao("reply", motivo=f" {motivo}\n")), esperado)

    def test_texto_ou_motivo_que_nao_e_frase_limpa_barra_a_sugestao(self):
        ruins = (None, 7, ["a frase"], "Veja com @perfil", "I kept 1234 5678 1234 5678 here", "A senha: abacaxizeiro")
        for campo in ("texto", "motivo"):
            for ruim in ruins:
                with self.subTest(campo=campo, ruim=ruim):
                    self.assertEqual(self.aceitas(sugestao("reply") | {campo: ruim}), [])

    def test_ponto_final_nao_descarta_o_texto(self):
        for texto in ("My fixture kept the original count.", "I kept the old count.\n\nYour build still passes."):
            with self.subTest(texto=texto):
                self.assertEqual(self.aceitas(sugestao("reply", texto)), [sugestao("reply", texto)])

    def test_escrita_que_barra_o_texto_esta_avisada_no_pedido(self):
        casos = (
            ("I do not trust that count", "do not"),
            ("Now I can utilize the old count", "utilize"),
            ("However I kept the old count", "however"),
            ("Thanks for the old count", "thanks"),
            ("Imagine the old count is gone", "imagine"),
            ("The count is back, folks", "folks"),
            ("The count was moved by me", "was moved by me"),
            ("Then the count got broken", "got broken"),
            ("I lost the count. No tests. No docs.", "No tests. No docs."),
            ("I kept the count. The rest? None.", "The rest? None."),
            ("I kept it. It worked. It stayed.", "três frases ou mais"),
            ("I ran " + "it and " * 12 + "it", "25 palavras"),
            ("one count\ntwo counts\nthree counts", "duas linhas seguidas"),
            ("I kept the same count on it. " + "I ran it with the old count and " * 4 + "it", "160 letras"),
        )
        for texto, aviso in casos:
            with self.subTest(texto=texto):
                self.assertEqual(self.aceitas(sugestao("reply", texto)), [])
                self.assertIn(aviso, sugestoes_x.ESCREVER)

    def test_dominio_sem_https_barra_texto_e_motivo(self):
        for ruim in ("site.com", "loja.com.br", "bun.sh", "main.py.com", "conta.py/entrar", "SITE.IO"):
            for campo in ("texto", "motivo"):
                with self.subTest(campo=campo, ruim=ruim):
                    self.assertEqual(self.aceitas(sugestao("reply") | {campo: f"My count is on {ruim} now"}), [])

    def test_nome_tecnico_com_ponto_passa(self):
        for nome in ("Node.js", "main.py", "package.json", "CLAUDE.md"):
            for campo in ("texto", "motivo"):
                with self.subTest(campo=campo, nome=nome):
                    ficha = sugestao("reply") | {campo: f"My count is in {nome} now"}
                    self.assertEqual(self.aceitas(ficha), [ficha])

    def test_emoji_barra_texto_e_motivo(self):
        for emoji in "⭐🚀☀✅⌚⏰⬛":
            for campo in ("texto", "motivo"):
                with self.subTest(campo=campo, emoji=emoji):
                    self.assertEqual(self.aceitas(sugestao("reply") | {campo: f"My count {emoji} is back"}), [])
        self.assertEqual(self.aceitas(sugestao("reply", "My count is 1\ufe0f\u20e3 now")), [])

    def test_ficha_com_post_ou_tipo_invalido_cai_sem_derrubar_a_seguinte(self):
        boa = sugestao("ideia", n=1)
        trocas = ({"n": n} for n in (-1, 2, 3, True, 0.0, "0", None))
        for troca in (*trocas, {"tipo": "dm"}, {"tipo": None}):
            with self.subTest(troca=troca):
                self.assertEqual(self.aceitas(sugestao("reply") | troca, boa, n_posts=2), [boa])

    def test_duas_versoes_do_mesmo_tipo_para_o_mesmo_post_caem_juntas(self):
        outra = sugestao("quote")
        self.assertEqual(self.aceitas(sugestao("reply"), sugestao("reply", "Another count"), outra), [outra])

    def test_le_o_json_mesmo_com_conversa_colada_em_volta(self):
        ficha = sugestao("reply")
        r = f"Segue:{resposta(ficha)}. Pronto"
        self.assertEqual(sugestoes_x_checks.candidatos(r, 1, {FONTE: "Uma medição"}), [ficha])

    def test_rejeita_fonte_inventada_e_texto_que_nao_passou_no_codigo(self):
        r = resposta(
            sugestao("reply", fonte=FONTE + "1"), sugestao("quote", texto="Um texto com @perfil"), sugestao("ideia")
        )
        self.assertEqual(sugestoes_x_checks.candidatos(r, 1, {FONTE: "Uma medição"}), [sugestao("ideia")])

    def test_duas_perguntas_nao_barram_o_texto_por_si_so(self):
        ficha = sugestao("reply", "Same fixture? Or did you change the input?")
        self.assertEqual(sugestoes_x_checks.candidatos(resposta(ficha), 1, {FONTE: "Uma medição"}), [ficha])

    def test_nao_aceita_parecer_duplicado_ausente_ou_com_booleano_implicito(self):
        propostas = [sugestao("reply"), sugestao("quote"), sugestao("ideia"), sugestao("reply", n=1)]
        r = json.dumps({"pareceres": [parecer(0), parecer(0, texto=False), parecer(1, contribuicao=1), parecer(3)]})
        self.assertEqual(sugestoes_x_checks.passaram(r, propostas), propostas[-1:])
