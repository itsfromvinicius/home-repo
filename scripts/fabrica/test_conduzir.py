import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from scripts.fabrica import conduzir, documentos_rodada, modelo_rodada, rodada
from scripts.fabrica.entrega import Recusa
from scripts.fabrica.test_rodada import comentario, plano, proposta


class Conduzir(unittest.TestCase):
    def test_execucao_identifica_ticket_sem_interpolar_texto_do_evento(self):
        fluxo = Path(".github/workflows/agent-entrevista.yml").read_text(encoding="utf-8")
        self.assertIn("  issues:\n    types: [labeled]", fluxo)
        self.assertIn("  issue_comment:\n    types: [created]", fluxo)
        nomes = [linha for linha in fluxo.splitlines() if linha.startswith("run-name:")]
        self.assertEqual(nomes, ["run-name: 'agent:entrevista #${{ github.event.issue.number }}'"])

    def test_somente_uma_vez(self):
        texto = rodada.montar("grilling", 1, proposta(), None)
        atual = rodada.ler([comentario(10, texto)], 1, lambda u: True)
        self.assertFalse(conduzir.avancar(atual, {}))
        atual.resposta = "sim"
        atual.resposta_id = 11
        self.assertTrue(conduzir.avancar(atual, {"comment": {"id": 11}}))
        self.assertFalse(conduzir.avancar(atual, {"comment": {"id": 12}}))

        self.assertFalse(conduzir.avancar(atual, {"comment": {"id": 9}}))
        atual.fase = "claro"
        self.assertFalse(conduzir.avancar(atual, {}))

    def test_modelo_recebe_so_a_resposta_vencedora_e_a_conversa(self):
        atual = rodada.Rodada("grilling", 2, "grilling", "", 3, "sim", 4)
        sessao = conduzir.Sessao(dict(title="Loja", body="Prazo"), {}, "grilling", atual, 1)
        comentarios = [
            comentario(1, "Contexto"),
            comentario(2, "Rodada 1: anterior"),
            comentario(4, "Rodada 2: sim"),
            comentario(5, "Rodada 2: não"),
        ]
        dados = conduzir.contexto(sessao, comentarios, dict(glossario="", base="abc"))
        self.assertEqual(dados["comentarios"], ["Contexto", "Rodada 2: sim"])

    def test_so_admite_issue_aberta_com_uma_marca_e_dois_autores_autorizados(self):
        git = Mock(repositorio="a/b")
        issue = dict(number=7, labels=[dict(name="agent:grilling")], state="open", user="dono")
        evento = dict(issue=issue, sender="dono", label=dict(name="agent:grilling"))
        for mudanca in (
            dict(user="leitor"),
            dict(state="closed"),
            dict(pull_request={}),
            dict(labels=[]),
            dict(labels=[dict(name="agent:wayfinder")]),
            dict(labels=[*issue["labels"], dict(name="agent:wayfinder")]),
        ):
            with self.subTest(mudanca=mudanca), patch.object(conduzir.entrada, "livre", return_value=True):
                git.pedir.return_value = dict(issue, **mudanca)
                self.assertIsNone(conduzir.admitir(git, evento, lambda u: u == "dono"))
        git.pedir.return_value = issue
        for mudanca in (dict(sender="leitor"), dict(label=dict(name="agent:wayfinder"))):
            with self.subTest(mudanca=mudanca), patch.object(conduzir.entrada, "livre", return_value=True):
                self.assertIsNone(conduzir.admitir(git, dict(evento, **mudanca), lambda u: u == "dono"))

    def test_leitura_incompleta_ou_adiantada_nao_decide(self):
        git = Mock()
        git.todas.return_value = [comentario(1, "Contexto")]
        for n in (0, 2):
            with self.subTest(n=n), self.assertRaises(Recusa):
                conduzir.ler_comentarios(git, dict(number=7, comments=n), lambda _: True)

    def test_pai_precisa_ser_mapa_aberto_do_mesmo_repositorio(self):
        git = Mock(repositorio="a/b")
        filho = dict(
            labels=[dict(name="wayfinder:grilling")], parent_issue_url="https://api.github.com/repos/a/b/issues/2"
        )
        mapa = dict(labels=[dict(name="wayfinder:map")], state="open")
        git.pedir.return_value = mapa
        self.assertIsNone(conduzir.pai(git, filho, "wayfinder"))
        for alteracao in (
            dict(labels=[]),
            dict(labels=[*filho["labels"], dict(name="wayfinder:map")]),
            dict(parent_issue_url="https://api.github.com/repos/c/d/issues/2"),
        ):
            with self.subTest(alteracao=alteracao):
                self.assertIsNone(conduzir.pai(git, dict(filho, **alteracao), "grilling"))
        for alteracao in (dict(state="closed"), dict(labels=[])):
            git.pedir.return_value = dict(mapa, **alteracao)
            self.assertIsNone(conduzir.pai(git, filho, "grilling"))

    @patch("scripts.fabrica.etapa.privacidade")
    def test_aviso_anterior_uma_vez_mesmo_se_outro_copiar(self, _):
        git = Mock()
        atual = rodada.Rodada("grilling", 3, "grilling", "", 5)
        sessao = conduzir.Sessao(dict(number=7), {}, "grilling", atual, 3)
        git.todas.return_value = []
        for n in (3, 4):
            conduzir.duplicada(git, sessao, dict(comment=comentario(6, f"Rodada {n}: cedo")))
        git.pedir.assert_not_called()
        texto = "Esta rodada (2) já foi respondida. Vale a primeira resposta."
        git.todas.return_value = [comentario(1, texto, 2), comentario(2, texto, 4)]
        evento = dict(comment=comentario(7, "Rodada 2: tarde"))
        conduzir.duplicada(git, sessao, evento)
        git.todas.return_value.append(comentario(8, texto, 3))
        conduzir.duplicada(git, sessao, evento)
        git.pedir.assert_called_once_with("POST", "issues/7/comments", dict(body=texto))

    def test_destino_largura_final(self):
        comentarios = []
        anterior = None
        for n, fase in enumerate(("destino", "largura", "final"), 1):
            dados = dict(proposta(), fase=fase)
            if fase == "final":
                dados.update(perguntas=[], depois=[], decisoes=["Exemplo de entrada:\n```json\n{}\n```"], mapa=plano())
            texto = rodada.montar("wayfinder", n, dados, anterior)
            comentarios.extend([comentario(n * 2, texto), comentario(n * 2 + 1, f"Rodada {n}: sim")])
            anterior = rodada.ler(comentarios, 1, lambda u: True)
        self.assertEqual(anterior.plano, plano())
        self.assertTrue(anterior.confirmada)

    def test_sem_neblina_para_sem_criar_mapa(self):
        anterior = rodada.Rodada("wayfinder", 2, "largura", "", 4, "sim", 5)
        fim = dict(fase="claro", decisoes=["Por envio"], depois=[], perguntas=[])
        texto = rodada.montar("wayfinder", 3, fim, anterior)
        self.assertIn("Não precisa de mapa", texto)
        with self.assertRaises(Recusa):
            rodada.montar("wayfinder", 1, fim, None)

    def test_prompt_inteiro(self):
        prompt = modelo_rodada.instrucoes("wayfinder")
        for p in modelo_rodada.SKILLS:
            self.assertIn((modelo_rodada.RAIZ / p).read_text(encoding="utf-8"), prompt)

    def test_documentos(self):
        base = {"glossario": "# Loja", "ultimo": 2}
        dados = {"termos": ["**Envio**: pacote"], "adr": None}
        self.assertEqual(documentos_rodada.mudancas(base, dados), {"GLOSSARY.md": "# Loja\n\n**Envio**: pacote\n"})
        dados["adr"] = {"slug": "../x", "texto": "# teste", "criterios": ["a", "b", "c"]}
        with self.assertRaises(Recusa):
            documentos_rodada.mudancas(base, dados)

    @patch("scripts.fabrica.conduzir.passo_do_mapa.fechar")
    @patch("scripts.fabrica.documentos_rodada.abrir_pr")
    def test_entrevista_sem_mapa_termina_sem_implementar(self, _, fechar):
        git = Mock(repositorio="a/b")
        git.todas.return_value = []
        issue = dict(number=1, labels=[dict(name="agent:grilling"), dict(name="needs-a-human")])
        atual = rodada.Rodada("grilling", 2, "final", "### Lista final\n\n- Envio\n\nConfirma a lista?", 12, "sim", 13)
        with patch("scripts.fabrica.etapa.privacidade"):
            conduzir.concluir(git, conduzir.Sessao(issue, {}, "grilling", atual, 1))
        fechar.assert_not_called()
        apagadas = [c.args[1] for c in git.pedir.call_args_list if c.args[0] == "DELETE"]
        self.assertEqual(["issues/1/labels/agent:grilling", "issues/1/labels/needs-a-human"], apagadas)
        self.assertEqual({}, conduzir.pai(git, dict(labels=[]), "grilling"))

    @patch("scripts.fabrica.conduzir.passo_do_mapa.fechar", create=True)
    @patch("scripts.fabrica.documentos_rodada.abrir_pr")
    def test_fecho_unico(self, pr, fechar):
        git = Mock(repositorio="a/b")
        fechar.return_value = None
        atual = rodada.Rodada("grilling", 2, "final", "### Lista final\n\n- Envio\n\nConfirma a lista?", 12, "sim", 13)
        conduzir.concluir(git, conduzir.Sessao({"number": 1}, {"number": 2}, "grilling", atual, 1))
        pr.assert_called_once()
        fechar.assert_called_once()
        self.assertEqual("Envio", fechar.call_args.args[-1][1])
        atual.texto = "### Lista final\n\n- Usar ### Lista final como título\n\nConfirma a lista?"
        conduzir.concluir(git, conduzir.Sessao({"number": 1}, {"number": 2}, "grilling", atual, 1))
        self.assertEqual(fechar.call_args.args[-1][1], "Usar ### Lista final como título")
        atual.texto = "### Lista final\n\n- " + "x" * 250 + "\n\nConfirma a lista?"
        conduzir.concluir(git, conduzir.Sessao({"number": 1}, {"number": 2}, "grilling", atual, 1))
        self.assertEqual(fechar.call_args.args[-1][1], "x" * 238)
