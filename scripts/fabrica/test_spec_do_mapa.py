import json
import tempfile
import unittest
from pathlib import Path

from scripts.fabrica import spec_do_mapa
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
        self.issues = [
            {
                "number": 10,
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
        if metodo == "DELETE":
            antes = self.issues[0]["labels"]
            self.issues[0]["labels"] = [um for um in antes if um["name"] != spec_do_mapa.ETIQUETA]
            if len(antes) == len(self.issues[0]["labels"]):
                raise ErroDoGitHub("404")
            return []
        if caminho == "issues":
            nova = {"number": 20 + len(self.issues), "author_association": "OWNER", **corpo}
            self.issues.append(nova)
            return nova
        self.comentarios.append(corpo["body"])
        return corpo

    def todas(self, caminho):
        assert caminho == "issues/10/sub_issues", caminho
        return self.filhas

    @property
    def specs(self):
        return self.issues[1:]


def etiquetar(github, **ambiente):
    mapa = github.issues[0]
    if spec_do_mapa.ETIQUETA not in [um["name"] for um in mapa["labels"]]:
        mapa["labels"] = [*mapa["labels"], {"name": spec_do_mapa.ETIQUETA}]
    evento = {"action": "labeled", "label": {"name": spec_do_mapa.ETIQUETA}, "issue": {"number": 10}, "sender": PESSOA}
    with tempfile.TemporaryDirectory() as pasta:
        arquivo = Path(pasta) / "evento.json"
        arquivo.write_text(json.dumps(evento), encoding="utf-8")
        base = {"GITHUB_EVENT_PATH": str(arquivo), "FABRICA_AGENTES": "ligada", "GITHUB_RUN_ATTEMPT": "1"}
        spec_do_mapa.rodar({**base, **ambiente}, github)


class SpecDoMapa(unittest.TestCase):
    def assert_recusa(self, github, *trechos):
        etiquetar(github)
        self.assertEqual(github.specs, [])
        self.assertEqual(len(github.comentarios), 1)
        for trecho in ("Não gerei a spec", *trechos):
            self.assertIn(trecho, github.comentarios[0])
        self.assertNotIn(spec_do_mapa.ETIQUETA, [um["name"] for um in github.issues[0]["labels"]])

    def test_etapa_em_aberto_no_mapa_e_recusada_com_motivo(self):
        for rotulo in ("needs-a-human", "agent:in-progress", "agent:queued", "agent:blocked", "agent:explore"):
            with self.subTest(rotulo=rotulo):
                self.assert_recusa(GitHub(rotulos=("wayfinder:map", rotulo)), "etapa em aberto", rotulo)

    def test_filha_aberta_e_recusada_com_o_link_e_a_etapa(self):
        abertas = [filha(14, True, "wayfinder:research"), filha(15, True, "bug")]
        self.assert_recusa(
            GitHub(filhas=[filha(11), *abertas]),
            f"filha aberta: {URL}/14 (etapa wayfinder:research)",
            f"filha aberta: {URL}/15",
        )

    def test_issue_que_nao_e_mapa_e_recusada(self):
        self.assert_recusa(GitHub(rotulos=("bug",)), "não é um mapa")

    def test_quem_nao_escreve_e_fabrica_desligada_sao_recusados(self):
        self.assert_recusa(GitHub(permissao="read"), "escrita")
        github = GitHub()
        etiquetar(github, FABRICA_AGENTES="")
        self.assertEqual(github.specs, [])
        self.assertIn("desligada", github.comentarios[0])
        repetida = GitHub()
        etiquetar(repetida, GITHUB_RUN_ATTEMPT="2")
        self.assertEqual(repetida.specs, [])

    def test_repetir_a_etiqueta_nao_cria_a_segunda_spec(self):
        github = GitHub()
        etiquetar(github)
        etiquetar(github)
        self.assertEqual(len(github.specs), 1)
        self.assertIn(f"já existe: {URL}/21", github.comentarios[-1])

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
        decisoes, perguntas = spec["body"].split("## Perguntas em aberto")
        self.assertIn(f"- [Formato]({URL}/11): usar texto simples.", decisoes)
        self.assertIn(f"- Guardar por trinta dias (#12) ([origem]({URL}/12))", decisoes)
        self.assertIn(f"## Fora do escopo\n\n- [Exportar]({URL}/13): fica para depois.", decisoes)
        for ausente in ("e-mail", "Quem apaga", "Uma spec", "uma linha por ticket"):
            self.assertNotIn(ausente, decisoes)
        self.assertIn("«Avisar por e-mail» está sem link. Onde isso foi decidido?", perguntas)
        self.assertIn("Quem apaga os antigos?", perguntas)
        self.assertIn(f"[Ticket 16]({URL}/16) fechou sem linha no mapa. O que ficou decidido?", perguntas)
        for coberto in (11, 12, 13, 17):
            self.assertNotIn(f"Ticket {coberto}", perguntas)
        self.assertIn(f"{URL}/21", github.comentarios[0])

    def test_mapa_sem_decisao_vira_pergunta(self):
        github = GitHub(corpo="## Destination\n\nUma spec.\n")
        etiquetar(github)
        self.assertIn("nenhuma decisão com link", github.specs[0]["body"])

    def test_texto_com_cara_de_segredo_nao_e_publicado(self):
        chave = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
        github = GitHub(corpo=f"## Decisions so far\n\n- [x]({URL}/11): {chave}\n")
        self.assert_recusa(github, "segredo")
        self.assertNotIn(chave, github.comentarios[0])


if __name__ == "__main__":
    unittest.main()
