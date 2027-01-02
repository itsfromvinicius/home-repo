import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from scripts.fabrica import estado, spec_do_mapa
from scripts.freios.github_api import ErroDoGitHub

REPO = "dono/projeto"
URL = f"https://github.com/{REPO}/issues"
PESSOA = {"login": "dona", "id": 1}
MAPA = f"""## Destination

Uma spec.

## Decisions so far

<!-- uma linha por ticket fechado -->

- [Formato]({URL}/11): usar texto
  simples.
- Guardar por trinta dias (#12)
- Avisar por e-mail

## Not yet specified

- Quem apaga os antigos?

## Out of scope

- [Exportar]({URL}/13): fica para depois.
"""


def filha(numero, aberta=False, rotulo="wayfinder:grilling", **mais):
    return {
        "number": numero,
        "title": f"Ticket {numero}",
        "state": "open" if aberta else "closed",
        "html_url": f"{URL}/{numero}",
        "labels": [{"name": rotulo}],
        **mais,
    }


class GitHub:
    repositorio = REPO

    def __init__(self, corpo=MAPA, filhas=(), rotulos=("wayfinder:map",), permissao="write"):
        self.filhas = list(filhas)
        self.permissao = permissao
        self.comentarios = []
        self.duvidas = []
        self.leituras = []
        self.geracoes = 0
        self.issues = [
            {
                "id": 1010,
                "sub_issues_summary": {"total": len(filhas)},
                "number": 10,
                "state": "open",
                "title": "Guardar [arquivos]",
                "body": corpo,
                "user": PESSOA,
                "labels": [{"name": nome} for nome in (*rotulos, spec_do_mapa.ETIQUETA)],
                "author_association": "OWNER",
            }
        ]

    def pedir(self, metodo, caminho, corpo=None):
        if caminho.startswith("collaborators/"):
            return {"permission": self.permissao, "user": PESSOA}
        if metodo == "GET" and caminho.startswith("issues?"):
            return self.issues if caminho.endswith("&page=1") else []
        if metodo == "GET":
            return self.issues[0]
        if caminho == "issues/10/labels":
            self.issues[0]["labels"].extend({"name": n} for n in corpo["labels"])
            return []
        if metodo == "DELETE":
            antes = self.issues[0]["labels"]
            nome = caminho.split("/")[-1].replace("%3A", ":")
            self.issues[0]["labels"] = [um for um in antes if um["name"] != nome]
            if len(antes) == len(self.issues[0]["labels"]):
                raise ErroDoGitHub("404")
            return []
        if caminho == "issues":
            nova = {"number": 20 + len(self.issues), "author_association": "OWNER", **corpo}
            nova["user"] = dict(id=41898282, login="github-actions[bot]")
            self.issues.append(nova)
            return nova
        return self.comentar(caminho, corpo)

    def comentar(self, caminho, corpo):
        if caminho == "issues/21/comments":
            self.duvidas.append(dict(user=self.specs[0]["user"], **corpo))
            return corpo
        self.comentarios.append(corpo["body"])
        return corpo

    def todas(self, caminho):
        self.leituras.append(caminho)
        if caminho.endswith("/comments"):
            if caminho == "issues/10/comments":
                return [
                    {"author_association": "OWNER", "html_url": f"{URL}/10#issuecomment-42", "body": "Resposta 10."}
                ]
            return self.duvidas if caminho == "issues/21/comments" else []
        assert caminho == "issues/10/sub_issues", caminho
        return self.filhas

    @property
    def specs(self):
        return self.issues[1:]


def proposta():
    return {
        "problema": "Há pedidos repetidos.",
        "solucao": "Reconhecer o mesmo pedido.",
        "historias": ["Como responsável, quero consultar o pedido para evitar repetições."],
        "decisoes": [{"proposta": "Reusar o identificador."}],
        "testes": [dict(origem=f"{URL}/10#issuecomment-42", trecho="Resposta 10.", sintese="Conferir o efeito.")],
        "costuras": [{"proposta": "Observar a saída pela tela."}],
        "fora_do_escopo": "Publicação.",
        "notas": "Consultar o histórico.",
        "perguntas_dono": ["Quem apaga os antigos?"],
        "perguntas_chief": ["Como tratar a repetição?"],
    }


def etiquetar(github, resultado=None, durante=None, **ambiente):
    mapa = github.issues[0]
    if spec_do_mapa.ETIQUETA not in [um["name"] for um in mapa["labels"]]:
        mapa["labels"] = [*mapa["labels"], {"name": spec_do_mapa.ETIQUETA}]
    evento = {"action": "labeled", "label": {"name": spec_do_mapa.ETIQUETA}, "issue": {"number": 10}, "sender": PESSOA}
    with tempfile.TemporaryDirectory() as pasta:
        arquivo = Path(pasta) / "evento.json"
        arquivo.write_text(json.dumps(evento), encoding="utf-8")
        base = {"GITHUB_EVENT_PATH": str(arquivo), "FABRICA_AGENTES": "ligada", "GITHUB_RUN_ATTEMPT": "1"}
        env = dict(base, RUNNER_TEMP=pasta, GITHUB_OUTPUT=str(Path(pasta, "saida")))
        env.update(ambiente)
        spec_do_mapa.rodar(env, github, "preparar")
        if Path(pasta, "mapa.json").exists():
            github.geracoes += 1
            env["SELO"] = Path(env["GITHUB_OUTPUT"]).read_text().strip().removeprefix("selo=")
            if durante:
                durante()
            Path(pasta, "spec.json").write_text(json.dumps(resultado or proposta()), encoding="utf-8")
            spec_do_mapa.rodar(env, github, "publicar")


class SpecDoMapa(unittest.TestCase):
    def assert_recusa(self, github, *trechos):
        etiquetar(github)
        self.assertEqual(github.specs, [])
        self.assertEqual(len(github.comentarios), 1)
        for trecho in ("Não gerei a spec", *trechos):
            self.assertIn(trecho, github.comentarios[0])
        self.assertNotIn(spec_do_mapa.ETIQUETA, [um["name"] for um in github.issues[0]["labels"]])

    def test_etapa_em_aberto_no_mapa_e_recusada_com_motivo(self):
        estados = ("needs-a-human", "agent:in-progress", "agent:queued", "agent:blocked", "agent:explore")
        for rotulo in (*estados, "fabrica:espera-conserto"):
            with self.subTest(rotulo=rotulo):
                self.assert_recusa(GitHub(rotulos=("wayfinder:map", rotulo)), "etapa em aberto", rotulo)

    def test_filha_aberta_e_recusada_com_o_link_e_a_etapa(self):
        abertas = [filha(14, True, "wayfinder:research"), filha(15, True, "bug")]
        self.assert_recusa(
            github := GitHub(filhas=[filha(11), *abertas]),
            f"filha aberta: {URL}/14 (etapa wayfinder:research)",
            f"filha aberta: {URL}/15",
        )
        self.assertEqual(github.geracoes, 0)
        self.assertNotIn("issues/14/comments", github.leituras)

    def test_issue_que_nao_e_mapa_e_recusada(self):
        self.assert_recusa(GitHub(rotulos=("bug",)), "não é um mapa")

    def test_quem_nao_escreve_e_fabrica_desligada_sao_recusados(self):
        self.assert_recusa(GitHub(permissao="read"), "escrita")
        github = GitHub()
        etiquetar(github, FABRICA_AGENTES="")
        self.assertEqual(github.specs, [])
        self.assertIn("desligada", github.comentarios[0])
        self.assertEqual(github.geracoes, 0)
        self.assertNotIn(spec_do_mapa.ETIQUETA, [r["name"] for r in github.issues[0]["labels"]])
        repetida = GitHub()
        etiquetar(repetida, GITHUB_RUN_ATTEMPT="2")
        self.assertEqual(repetida.specs, [])

    def test_spec_marcada_como_filha_devolve_link_sem_nova_reserva(self):
        for aberta in (True, False):
            with self.subTest(aberta=aberta):
                spec = filha(21, aberta, body=spec_do_mapa.marca(10), author_association="OWNER")
                api = GitHub(filhas=[spec])
                api.issues.append(spec)
                etiquetar(api)
                self.assertIn(f"já existe: {URL}/21", api.comentarios[0])
                self.assertNotIn("filha aberta", api.comentarios[0])
                self.assertEqual(api.geracoes, 0)
                self.assertEqual(api.specs, [spec])
        outra = filha(22, True, body="Pesquisa", author_association="OWNER")
        api = GitHub(filhas=[outra])
        api.issues.append(outra)
        etiquetar(api)
        self.assertIn(f"filha aberta: {URL}/22", api.comentarios[0])
        self.assertEqual(api.geracoes, 0)
        self.assertEqual(api.issues[1:], [outra])

    def test_spec_nasce_filha_pelo_id_do_mapa(self):
        github = GitHub()
        etiquetar(github)
        self.assertEqual(github.specs[0].get("parent_issue_id"), 1010)

    def test_repetir_a_etiqueta_nao_cria_a_segunda_spec(self):
        github = GitHub()
        etiquetar(github)
        etiquetar(github)
        self.assertEqual(len(github.specs), 1)
        self.assertIn(f"já existe: {URL}/21", github.comentarios[-1])

        self.assertEqual(github.geracoes, 1)
        self.assertNotIn(estado.ATIVA, [r["name"] for r in github.issues[0]["labels"]])

    def test_sem_origem_ou_com_mapa_alterado_nao_publica(self):
        for campo in ("decisoes", "testes"):
            github = GitHub()
            etiquetar(
                github,
                {
                    **proposta(),
                    "testes": [],
                    campo: [{"origem": URL + "/999", "trecho": "inventada", "sintese": "Ação"}],
                },
            )
            self.assertEqual([], github.specs)
            self.assertIn("fonte", github.comentarios[0])
        github = GitHub()
        etiquetar(github, durante=lambda: github.issues[0].update(body="mudou"))
        self.assertEqual([], github.specs)
        self.assertIn("mudou", github.comentarios[0])

    def test_paginar_ate_a_spec_real_sem_aceitar_pr_ou_bot_com_identidade_divergente(self):
        bot = dict(id=41898282, login="github-actions[bot]")
        legitima = {"number": 44, "body": spec_do_mapa.marca(10), "user": bot, "state": "closed"}
        primeira = [
            dict(legitima, number=30, pull_request={"url": "outra"}),
            dict(legitima, number=31, user=dict(bot, id=1)),
            dict(legitima, number=32, user=dict(bot, login="outro")),
            dict(legitima, number=33, user=dict(bot, id=41898283)),
            dict(legitima, number=34, user=dict(bot, login="automacao")),
        ] + [{}] * 95
        api = GitHub()
        paginas = {1: primeira, 2: [legitima]}
        api.pedir = lambda metodo, caminho: paginas.pop(int(caminho.split("=")[-1]))
        self.assertEqual(spec_do_mapa.spec_existente(api, 10), 44)
        self.assertEqual(paginas, {})
        paginas[1] = primeira[:99]
        self.assertIsNone(spec_do_mapa.spec_existente(api, 10))

    def test_limite_exato_da_issue_e_marca_unica(self):
        api = GitHub()
        etiquetar(api)
        faltam = 65536 - len(api.specs[0]["body"])
        for extra in (0, 1):
            api = GitHub()
            texto = proposta()
            texto["problema"] += "x" * (faltam + extra)
            etiquetar(api, texto)
            if extra:
                self.assertEqual(api.specs, [])
                self.assertIn("tamanho", api.comentarios[0])
            else:
                self.assertEqual(len(api.specs[0]["body"]), 65536)
        api = GitHub()
        api.issues[0]["title"] = spec_do_mapa.marca(11)
        self.assert_recusa(api, "identificação")
        with patch.object(spec_do_mapa, "montar", return_value=("Sem identificação", "")):
            self.assert_recusa(GitHub(), "identificação")

    def test_mapa_fechado_pr_reserva_perdida_ou_pedido_retirado(self):
        for alteracao in ({"state": "closed"}, {"state": "unknown"}, {"pull_request": {"url": "outra"}}):
            api = GitHub()
            api.issues[0].update(alteracao)
            self.assert_recusa(api, "não está aberto")
        api = GitHub()
        etiquetar(api, durante=lambda: api.issues[0]["labels"].pop())
        self.assertEqual(api.specs, [])
        self.assertIn("reserva", api.comentarios[0])
        api = GitHub()
        etiquetar(api, durante=lambda: api.issues[0]["labels"].pop(1))
        self.assertEqual(api.specs, [])
        self.assertEqual(api.comentarios, [])
        self.assertEqual(api.issues[0]["labels"], [{"name": "wayfinder:map"}])

    def test_lista_do_mapa_separa_itens_e_continuacoes(self):
        corpo = """Fora
## Decisions so far
### Título
##nota
- Primeiro
  - Segundo
 continuação
Texto solto
1. - conteúdo
"""
        self.assertEqual(
            spec_do_mapa.itens(corpo, spec_do_mapa.DECIDIDO),
            ["##nota", "Primeiro", "Segundo continuação", "Texto solto", "- conteúdo"],
        )

    def test_decisao_pode_referir_todas_as_fontes_por_numero_e_url(self):
        linha = f"#10 {URL}/10 {URL}/10#issuecomment-42 #11 {URL}/11"
        api = GitHub(corpo="## Decisions so far\n- " + linha, filhas=[filha(11)])
        etiquetar(api)
        antes, perguntas = api.specs[0]["body"], api.duvidas[0]["body"]
        self.assertIn(linha, antes)
        self.assertNotIn("Ticket 11", perguntas)
        linha = f"#11 {URL}/99"
        api = GitHub(corpo="## Decisions so far\n- " + linha, filhas=[filha(11)])
        etiquetar(api)
        antes, perguntas = api.specs[0]["body"], api.duvidas[0]["body"]
        self.assertNotIn(linha, antes)
        self.assertIn(linha, perguntas)

    def test_falta_de_permissao_inclui_erro_da_api_e_id_trocado(self):
        for ident in (0, 2):
            api = Mock()
            api.pedir.return_value = {"user": {"id": ident}, "permission": "write"}
            self.assertFalse(spec_do_mapa.escreve(api, PESSOA))
        api.pedir.side_effect = ErroDoGitHub("403")
        motivo = spec_do_mapa.recusa_do_pedido(api, {"sender": PESSOA}, {"user": PESSOA}, {"FABRICA_AGENTES": "ligada"})
        self.assertIn("não tem escrita", motivo)

    def test_estado_inesperado_nao_libera_o_pedido(self):
        api = GitHub()
        etiquetar(api, FABRICA_AGENTES="pausada")
        self.assertEqual(api.geracoes, 0)
        self.assertIn("desligada", api.comentarios[0])
        mapa = GitHub(rotulos=("wayfinder:map", estado.ATIVA)).issues[0]
        self.assertTrue(spec_do_mapa.pendencias(mapa))
        ocupado = GitHub(rotulos=("wayfinder:map", estado.ATIVA))
        self.assert_recusa(ocupado, "etapa em aberto")
        self.assertIn({"name": estado.ATIVA}, ocupado.issues[0]["labels"])
        self.assertTrue(spec_do_mapa.filhas_abertas([dict(filha(9), state="aberta")]))

    def test_recusa_selo_diferente_nas_duas_direcoes(self):
        api = GitHub()
        dados = spec_do_mapa.fontes(api, api.issues[0], [])
        for selo in ("0" * 64, "f" * 64):
            with self.assertRaisesRegex(spec_do_mapa.Recusa, "mudou"):
                spec_do_mapa.publicar(api, api.issues[0], dados, {"SELO": selo})

    def test_recusa_arquivo_ausente_ou_link(self):
        with tempfile.TemporaryDirectory() as pasta:
            env = {"RUNNER_TEMP": pasta}
            with self.assertRaisesRegex(spec_do_mapa.Recusa, "outra falha"):
                spec_do_mapa.redacao(env)
            original = Path(pasta, "original")
            original.write_text(json.dumps(proposta()))
            Path(pasta, "spec.json").symlink_to(original)
            with self.assertRaisesRegex(spec_do_mapa.Recusa, "outra falha"):
                spec_do_mapa.redacao(env)

    def test_sem_citacoes_nao_publica(self):
        api = GitHub()
        etiquetar(api, {**proposta(), "testes": []})
        self.assertEqual(api.specs, [])
        self.assertIn("nenhuma citação", api.comentarios[0])
        self.assertEqual(api.issues[0]["labels"], [{"name": "wayfinder:map"}])

    def test_formato_invalido_recusa_e_solta_reserva(self):
        incompleta = proposta()
        del incompleta["solucao"]
        for saida in (incompleta, {**proposta(), "comando": "texto reservado"}):
            with self.subTest(campos=list(saida)):
                api = GitHub()
                etiquetar(api, saida)
                self.assertEqual(api.specs, [])
                self.assertEqual(api.geracoes, 1)
                self.assertIn("formato inválido", api.comentarios[0])
                self.assertNotIn("texto reservado", api.comentarios[0])
                self.assertEqual(api.issues[0]["labels"], [{"name": "wayfinder:map"}])

    def test_falha_do_job_nao_publica_nem_repete_o_diagnostico_bruto(self):
        for codigo, categoria in (
            ("cota", "cota acabou"),
            ("tempo", "tempo esgotado"),
            ("formato", "formato inválido"),
            ("texto reservado", "outra"),
        ):
            with self.subTest(codigo=codigo):
                api = GitHub()
                etiquetar(api, FALHA_SPEC=codigo)
                self.assertEqual(api.specs, [])
                self.assertIn(categoria, api.comentarios[0])
                self.assertNotIn("texto reservado", api.comentarios[0])
                self.assertEqual(api.issues[0]["labels"], [{"name": "wayfinder:map"}])
                if codigo == "cota":
                    self.assertNotIn("Resolva", api.comentarios[0])
                    self.assertIn("após o reset", api.comentarios[0])
                    self.assertIn("agent:spec", api.comentarios[0])

    def test_marca_escrita_por_estranho_nao_impede_a_spec(self):
        github = GitHub()
        github.issues.append({"number": 9, "author_association": "NONE", "body": spec_do_mapa.marca(10)})
        etiquetar(github)
        self.assertEqual(len(github.specs), 2)

    def test_spec_traz_as_decisoes_com_link_e_pergunta_o_que_falta(self):
        github = GitHub(filhas=[filha(11), filha(12), filha(13), filha(16), filha(17, state_reason="duplicate")])
        etiquetar(github)
        [spec] = github.specs
        self.assertEqual(spec["title"], "Spec: Guardar [arquivos]")
        self.assertTrue(spec["body"].startswith(f"Saiu do mapa [Guardar (arquivos)]({URL}/10).\n"))
        decisoes, perguntas = spec["body"], github.duvidas[0]["body"]
        self.assertIn(f"- [Formato]({URL}/11): usar texto simples.", decisoes)
        self.assertIn("Guardar por trinta dias", decisoes)
        self.assertIn(f"## Fora do escopo\n\n- [Exportar]({URL}/13): fica para depois.", decisoes)
        for ausente in ("e-mail", "Quem apaga", "Uma spec", "uma linha por ticket"):
            self.assertNotIn(ausente, decisoes)
        self.assertIn("«Avisar por e-mail» está sem link. Onde isso foi decidido?", perguntas)
        self.assertIn("Quem apaga os antigos?", perguntas)
        self.assertIn(f"[Ticket 16]({URL}/16) fechou sem linha no mapa. O que ficou decidido?", perguntas)
        for coberto in (11, 12, 13, 17):
            self.assertNotIn(f"Ticket {coberto}", perguntas)
        self.assertIn(f"{URL}/21", github.comentarios[-1])

    def test_cor_nao_e_issue_e_secoes_da_skill_estao_presentes(self):
        github = GitHub(corpo="## Decisions so far\n- Cor #123456\n")
        etiquetar(github)
        texto = github.specs[0]["body"]
        self.assertNotIn("/issues/123456", texto)
        self.assertIn("Cor #123456", github.duvidas[0]["body"])
        for nome in ("Problema", "Solução", "Histórias de usuário", "Decisões de implementação", "Decisões de teste"):
            self.assertEqual(texto.count(f"## {nome}\n"), 1)

    def test_mapa_sem_decisao_vira_pergunta(self):
        github = GitHub(corpo="## Destination\n\nUma spec.\n")
        etiquetar(github)
        self.assertIn("nenhuma decisão com link", github.duvidas[0]["body"])

    def test_texto_com_cara_de_segredo_nao_e_publicado(self):
        chave = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
        github = GitHub(corpo=f"## Decisions so far\n\n- [x]({URL}/11): {chave}\n")
        self.assert_recusa(github, "segredo")
        self.assertNotIn(chave, github.comentarios[0])


if __name__ == "__main__":
    unittest.main()
