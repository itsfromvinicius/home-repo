import unittest

from scripts.fabrica import escopo_spec as escopo
from scripts.fabrica.entrega import Recusa

REPO = "dona/projeto"
SPEC = {
    "number": 4,
    "title": "Escolha",
    "body": """## Histórias de usuário

1. Responder uma vez.
2. Conferir o histórico.

## Decisões de implementação

Pular não vota.""",
}
A = dict(
    titulo="Votar", entrega="Posso responder uma vez.", criterios=["Segundo voto recusado."], historias=[1], depende=[]
)
B = dict(titulo="Histórico", entrega="Vejo meu voto.", criterios=["O voto aparece."], historias=[2], depende=[])


def comentario(texto, login="dona"):
    return {"id": 19, "user": {"login": login}, "body": texto}


class FatiasIdenticas(unittest.TestCase):
    def test_titulo_ate_duzentos_caracteres(self):
        sim = comentario(escopo.confirmacao(SPEC))
        plano = [dict(A, titulo="a" * 200), B]
        self.assertEqual(escopo.conferir(REPO, SPEC, [sim], plano), plano)
        plano[0]["titulo"] += "a"
        with self.assertRaisesRegex(Recusa, "encurte o título"):
            escopo.conferir(REPO, SPEC, [sim], plano)

    def test_duas_fatias_identicas_param_a_divisao(self):
        sim = comentario(escopo.confirmacao(SPEC))
        with self.assertRaisesRegex(Recusa, "repete"):
            escopo.conferir(REPO, SPEC, [sim], [A, dict(A, titulo="Outro", entrega=" POSSO  responder uma vez!"), B])

    def test_preparar_expandir_migrar_e_contrair(self):
        plano = [
            dict(A, historias=[], entrega="Preparar"),
            dict(A, historias=[], entrega="Expandir", depende=[1]),
            dict(A, historias=[1, 2], depende=[2]),
            dict(B, historias=[1, 2], depende=[2]),
            dict(B, historias=[], entrega="Contrair", depende=[3, 4]),
        ]
        sim = comentario(escopo.confirmacao(SPEC))
        self.assertEqual(escopo.conferir(REPO, SPEC, [sim], plano), plano)

    def test_fatia_repetida_para_mesmo_com_todas_as_historias_cobertas(self):
        spec = {**SPEC, "body": "## Histórias\n\n1. Um.\n2. Dois.\n3. Três.\n4. Quatro."}
        sim = comentario(escopo.confirmacao(spec))
        plano = [dict(A, entrega=str(n), historias=[n]) for n in (1, 1, 2, 3, 4)]
        with self.assertRaisesRegex(Recusa, "A fatia 2 repete a entrega da fatia 1"):
            escopo.conferir(REPO, spec, [sim], plano)

    def test_mudar_dependencia_ou_ordem_nao_distingue_entregas(self):
        sim = comentario(escopo.confirmacao(SPEC))
        for plano in ([A, B, dict(A, depende=[2])], [dict(A, historias=[1, 2]), dict(A, historias=[2, 1])]):
            with self.subTest(plano=plano), self.assertRaisesRegex(Recusa, "repete a entrega da fatia 1"):
                escopo.conferir(REPO, SPEC, [sim], plano)

    def test_mesma_historia_em_entregas_diferentes_sem_dependencia(self):
        sim = comentario(escopo.confirmacao(SPEC))
        plano = [A, dict(B, historias=[1, 2])]
        self.assertEqual(escopo.conferir(REPO, SPEC, [sim], plano), plano)


class Parecer(unittest.TestCase):
    def setUp(self):
        self.sim = comentario(escopo.confirmacao(SPEC))
        self.origem = escopo.origem(REPO, SPEC, [self.sim])

    def test_reordena_e_agrupa_sem_novo_voto(self):
        for plano in (
            [A, B],
            [B, A],
            [A, dict(B, depende=[1])],
            [dict(A, historias=[2, 1])],
        ):
            self.assertEqual(escopo.conferir(REPO, SPEC, [self.sim], plano), plano)
        self.assertIn("https://github.com/dona/projeto/issues/4#issuecomment-19", self.origem)
        self.assertIn(escopo.versao(SPEC), self.origem)

    def test_mostra_so_a_promessa_perdida_versao_e_origem(self):
        with self.assertRaises(Recusa) as erro:
            escopo.conferir(REPO, SPEC, [self.sim], [A])
        texto = str(erro.exception)
        self.assertIn("Faltou (2): Conferir o histórico.", texto)
        self.assertNotIn("Responder uma vez.", texto)
        self.assertIn(self.origem, texto)
        self.assertIn("?", texto)

    def test_historia_em_duas_fatias_nao_perde_a_confirmacao(self):
        plano = [A, dict(B, historias=[1, 2], depende=[1])]
        self.assertEqual(escopo.conferir(REPO, SPEC, [self.sim], plano), plano)
        with self.assertRaisesRegex(Recusa, "Faltou \\(2\\)"):
            escopo.conferir(REPO, SPEC, [self.sim], [A, A])

    def test_recusa_campos_invalidos_e_referencias_inventadas(self):
        for plano in (
            [A, dict(B, texto="Apagar o histórico")],
            [A, dict(B, extra=[2])],
            [A, dict(B, criterios=[])],
            [A, dict(B, criterios=["ver #91"])],
            [A, dict(B, criterios=[False])],
            [A, dict(B, titulo=" ")],
            [A, dict(B, entrega="<!-- tarefa-da-spec:1 -->")],
            [A, dict(B, entrega="https://example.org")],
            [A, dict(B, historias=[3])],
            [A, dict(B, historias=[2, 3])],
            [dict(A, historias=[True]), B],
            [dict(A, depende=[2]), B],
            [A, dict(B, depende=[1, 1])],
            None,
        ):
            with self.subTest(plano=plano), self.assertRaises(Recusa):
                escopo.conferir(REPO, SPEC, [self.sim], plano)

    def test_prefixo_de_endereco_citado_nao_para_a_divisao(self):
        real = "aceito só com https:// ou caminho do próprio servidor"
        for texto in (
            real,
            "https://",
            "Só https://.",
            "Use https://, nunca outro",
            "(https://)",
            "`https://`",
            '"https://": recusado?',
        ):
            for fatia in (dict(B, titulo=texto), dict(B, entrega=texto), dict(B, criterios=[texto])):
                with self.subTest(fatia=fatia):
                    self.assertEqual(escopo.conferir(REPO, SPEC, [self.sim], [A, fatia]), [A, fatia])

    def test_prefixos_entre_aspas_colados_a_pontuacao_nao_param_a_divisao(self):
        for texto in (
            "aceita `https://`/`http://`",
            '"https://"/"http://"',
            "“https://”|‘http://’|nenhum",
            "«https://»/outro",
        ):
            fatia = dict(B, titulo=texto, entrega=texto, criterios=[texto])
            with self.subTest(texto=texto):
                try:
                    plano = escopo.conferir(REPO, SPEC, [self.sim], [A, fatia])
                except Recusa as erro:
                    self.fail(str(erro))
                self.assertEqual(plano, [A, fatia])
        for texto in ("https://'servidor/caminho", "https://`servidor", "`https://`/`http://servidor`"):
            with self.subTest(texto=texto), self.assertRaises(Recusa):
                escopo.conferir(REPO, SPEC, [self.sim], [A, dict(B, entrega=texto)])

    def test_continuam_recusados_endereco_link_numero_e_controle(self):
        for texto in (
            "https://example.org",
            "Abra ftp://servidor/arquivo",
            "file:///etc/hosts",
            "http://[::1]",
            "x-app://abrir",
            "https://.oculto",
            "https://)/caminho",
            "https://$HOST",
            "github.com/dona/projeto",
            "[aqui](pagina)",
            "ver #91",
            "menor <",
            "maior >",
            "duas\nlinhas",
            "nulo\x00",
        ):
            for fatia in (dict(B, titulo=texto), dict(B, entrega=texto), dict(B, criterios=[texto])):
                with self.subTest(fatia=fatia), self.assertRaises(Recusa):
                    escopo.conferir(REPO, SPEC, [self.sim], [A, fatia])

    def test_recusa_cita_tarefa_campo_e_trecho_sem_link_nem_mencao(self):
        longo = "começo distante " * 5 + "avise @dona em https://example.org/pagina" + " fim distante" * 5
        casos = (
            (dict(B, titulo="ver #91"), "título", "`ver #91`"),
            (dict(B, entrega="a `crase` <!-- x"), "entrega", "`a 'crase' <! -- x`"),
            (dict(B, criterios=["ok", "duas\nlinhas"]), "critério 2", "`duas\\nlinhas`"),
        )
        for fatia, campo, trecho in casos:
            with self.subTest(campo=campo), self.assertRaises(Recusa) as erro:
                escopo.conferir(REPO, SPEC, [self.sim], [A, fatia])
            self.assertIn(f"Fatia 2, campo {campo}: tire ou reescreva o trecho {trecho}.", str(erro.exception))
        with self.assertRaises(Recusa) as erro:
            escopo.conferir(REPO, SPEC, [self.sim], [A, dict(B, entrega=longo)])
        trecho = str(erro.exception).split("o trecho ")[1]
        self.assertRegex(trecho, r"^`[^`]*@dona em https://example\.org[^`]*`\.$")
        self.assertLess(len(trecho), 70)

    def test_trecho_tem_vinte_caracteres_de_cada_lado_e_preserva_barra(self):
        casos = (
            ("abcdefghijklmnopqrstuvwxyz#1ABCDEFGHIJKLMNOPQRSTUVWXYZ", "ghijklmnopqrstuvwxyz#1ABCDEFGHIJKLMNOPQRST"),
            (r"pasta\nova #1", r"pasta\nova #1"),
        )
        for texto, trecho in casos:
            with self.subTest(texto=texto), self.assertRaises(Recusa) as erro:
                escopo.conferir(REPO, SPEC, [self.sim], [A, dict(B, entrega=texto)])
            self.assertTrue(str(erro.exception).endswith(f"o trecho `{trecho}`."))

    def test_recusa_nao_mostra_segredo_em_endereco(self):
        senha = "Zq9" + "vT4mLp2"
        texto = "x" * 30 + f" https://robo:{senha}@servidor.interno/caminho"
        with self.assertRaises(Recusa) as erro:
            escopo.conferir(REPO, SPEC, [self.sim], [A, dict(B, entrega=texto)])
        self.assertNotIn(senha[:5], str(erro.exception))

    def test_campo_vazio_ou_que_nao_e_texto_e_citado(self):
        for valor in (" ", False):
            with self.subTest(valor=valor), self.assertRaisesRegex(Recusa, "Fatia 2, campo entrega: escreva um texto"):
                escopo.conferir(REPO, SPEC, [self.sim], [A, dict(B, entrega=valor)])

    def test_voto_ou_sim_de_outra_pessoa_nao_confirma(self):
        for comentarios in (
            [],
            [comentario("Prefiro A")],
            [comentario(self.sim["body"], "outra")],
        ):
            with self.assertRaisesRegex(Recusa, escopo.confirmacao(SPEC)):
                escopo.origem(REPO, SPEC, comentarios)

    def test_outra_versao_ou_issue_nao_herda_confirmacao(self):
        for mudanca in (
            {"title": "Outro"},
            {"body": SPEC["body"] + "!"},
            {"number": 5},
        ):
            with self.assertRaises(Recusa):
                escopo.origem(REPO, {**SPEC, **mudanca}, [self.sim])

    def test_divisao_completa_sem_confirmacao_desta_versao_para(self):
        editada = {**SPEC, "body": SPEC["body"] + "!"}
        for spec, comentarios in ((SPEC, []), (SPEC, [comentario("Prefiro A")]), (editada, [self.sim])):
            with self.subTest(comentarios=comentarios), self.assertRaisesRegex(Recusa, escopo.confirmacao(spec)):
                escopo.conferir(REPO, spec, comentarios, [A, B])

    def test_extremos_de_fatias_e_referencias(self):
        plano = [dict(A, entrega=str(n), historias=[n], depende=[n - 1] if n > 1 else []) for n in range(1, 102)]
        for n in (100, 101):
            corpo = "## Histórias\n" + "\n".join(f"{i}. Entrega. Prova." for i in range(1, n + 1))
            spec = {**SPEC, "body": corpo}
            sim = [comentario(escopo.confirmacao(spec))]
            self.assertEqual(escopo.historias(spec)[0], "Entrega. Prova.")
            if n == 100:
                self.assertEqual(escopo.conferir(REPO, spec, sim, plano[:n]), plano[:n])
            else:
                with self.assertRaises(Recusa):
                    escopo.conferir(REPO, spec, sim, plano)
        for fatia in ({"historias": [1]}, dict(A, depende=[0]), dict(A, depende=[1]), dict(A, historias=[1, 0])):
            with self.assertRaises(Recusa):
                escopo.conferir(REPO, SPEC, [self.sim], [fatia, B])
        with self.assertRaises(Recusa):
            escopo.origem(REPO, SPEC, [comentario(self.sim["body"], "ana")])

    def test_formato_manual_e_numeracao_quebrada(self):
        manual = SPEC["body"].replace("Histórias de usuário", "Histórias")
        self.assertEqual(
            escopo.historias({"body": manual}),
            ["Responder uma vez.", "Conferir o histórico."],
        )
        for corpo in (
            "",
            manual.replace("2.", "3."),
            manual.replace("2.", "-"),
            manual + "\n## Histórias\n",
        ):
            with self.assertRaises(Recusa):
                escopo.historias({"body": corpo})
