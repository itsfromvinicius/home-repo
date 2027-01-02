import contextlib
import io
import json
import re
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from scripts.fabrica import ronda
from scripts.fabrica.simulador import GitHubSimulado, Interrompido, Simulador
from scripts.freios.de_fora import ler_lista
from scripts.freios.github_api import ErroDoGitHub

UM = "dono/um"
DOIS = "dono/dois"
LISTA = {
    UM: {"agente": {"botao": "BOTAO_UM", "vagas": 1}},
    DOIS: {"agente": {"botao": "BOTAO_DOIS", "vagas": 1}},
    "dono/so-freios": {"ligado": True},
}
LIGADOS = {"FABRICA_AGENTES": "ligada", "BOTAO_UM": "ligada", "BOTAO_DOIS": "ligada"}
PESSOAS = {"dona": (1, "admin"), "fora": (2, "read")}


def pessoa(nome):
    return {"login": nome, "id": PESSOAS[nome][0]}


class Repo(Simulador):
    def __init__(self, nome):
        super().__init__(nome, {})
        self.issues = {}
        self.comentarios = {}
        self.eventos = {}
        self.hora = 0

    def issue(self, numero, autor="dona"):
        self.issues[numero] = {"number": numero, "state": "open", "user": pessoa(autor), "labels": []}
        self.comentarios[numero] = []
        self.eventos[numero] = []
        return self

    def etiquetar(self, numero, nome, quem="dona", *, por=True):
        marcas = self.issues[numero]["labels"]
        marcas[:] = [m for m in marcas if m["name"] != nome] + ([{"name": nome}] if por else [])
        self.hora += 1
        evento = "labeled" if por else "unlabeled"
        quando = f"2027-01-01T00:{self.hora:02d}:00Z"
        self.eventos[numero].append(
            {"event": evento, "label": {"name": nome}, "actor": pessoa(quem), "created_at": quando}
        )
        return self

    def pedir_trabalho(self, numero, quem="dona", autor="dona"):
        return self.issue(numero, autor).etiquetar(numero, "agent:implement", quem)

    def respostas(self, numero):
        return [c["body"] for c in self.comentarios[numero]]

    def _ler(self, rota):
        partes = urlsplit(rota)
        if partes.path == "issues":
            consulta = parse_qs(partes.query)
            estado, marca = consulta["state"][0], consulta["labels"][0]
            achadas = [
                i
                for i in self.issues.values()
                if estado in ("all", i["state"]) and marca in {m["name"] for m in i["labels"]}
            ]
            return json.loads(json.dumps(achadas if consulta["page"] == ["1"] else []))
        if dono := re.fullmatch(r"collaborators/(.+)/permission", partes.path):
            nome = dono[1]
            return {"permission": PESSOAS[nome][1], "user": pessoa(nome)}
        numero, qual = re.fullmatch(r"issues/(\d+)/(comments|events)", partes.path).groups()
        lista = self.comentarios if qual == "comments" else self.eventos
        return json.loads(json.dumps(lista[int(numero)]))

    def _pela_api(self, metodo, rota, corpo):
        if achada := re.fullmatch(r"issues/(\d+)/comments", rota):
            todos = [c for lista in self.comentarios.values() for c in lista]
            novo = {"id": len(todos) + 1, "author_association": "OWNER", **corpo}
            self.comentarios[int(achada[1])].append(novo)
        elif achada := re.fullmatch(r"issues/comments/(\d+)", rota):
            alvo = [c for lista in self.comentarios.values() for c in lista if c["id"] == int(achada[1])]
            alvo[0].update(corpo)
        elif metodo == "POST" and (achada := re.fullmatch(r"issues/(\d+)/labels", rota)):
            for nome in corpo["labels"]:
                self.etiquetar(int(achada[1]), nome)
        elif metodo == "DELETE" and (achada := re.fullmatch(r"issues/(\d+)/labels/(.+)", rota)):
            self.etiquetar(int(achada[1]), achada[2], por=False)
        else:
            raise AssertionError(f"o simulador não conhece {metodo} {rota}")


class Ronda(unittest.TestCase):
    def setUp(self):
        self.um, self.dois = Repo(UM), Repo(DOIS)
        self.fabrica = Repo("dono/fabrica")
        GitHubSimulado(self.fabrica, self.um, self.dois)

    def rodar(self, variaveis=LIGADOS, lista=LISTA):
        with contextlib.redirect_stdout(io.StringIO()) as saida:
            self.falhas = ronda.rodar(self.fabrica, lista, variaveis)
        return saida.getvalue()

    def estado(self, repo, numero):
        respostas = repo.respostas(numero)
        self.assertEqual(len(respostas), 1, respostas)
        return re.match(r"<!-- fabrica:pedido (\w+) -->\n", respostas[0])[1]

    def test_quem_tem_escrita_e_aceito_e_o_outro_repo_nao_muda(self):
        self.um.pedir_trabalho(7)
        self.dois.issue(7)
        self.rodar()
        self.assertEqual(self.estado(self.um, 7), "aceito")
        self.assertIn("Aceito", self.um.respostas(7)[0])
        self.assertEqual(self.dois.efeitos, [])
        self.assertEqual(self.fabrica.efeitos, [])

    def test_quem_nao_tem_escrita_e_recusado_com_o_motivo(self):
        self.um.pedir_trabalho(1, quem="fora")
        self.um.pedir_trabalho(2, autor="fora")
        self.rodar()
        self.assertEqual((self.estado(self.um, 1), self.estado(self.um, 2)), ("recusado", "recusado"))
        self.assertIn("quem pôs a etiqueta não tem escrita", self.um.respostas(1)[0])
        self.assertIn("quem abriu a issue não tem escrita", self.um.respostas(2)[0])

    def test_issue_parada_e_recusada_com_o_motivo(self):
        self.um.pedir_trabalho(1).etiquetar(1, "needs-a-human")
        self.rodar()
        self.assertEqual(self.estado(self.um, 1), "recusado")
        self.assertIn("needs-a-human", self.um.respostas(1)[0])

    def test_botao_desligado_nao_toca_o_repo(self):
        for valor in (None, "", "desligada", "sim"):
            self.um.pedir_trabalho(1)
            self.dois.pedir_trabalho(2)
            variaveis = {**LIGADOS, "BOTAO_UM": valor}
            if valor is None:
                del variaveis["BOTAO_UM"]
            self.rodar(variaveis)
            self.assertEqual((self.um.efeitos, self.um.respostas(1)), ([], []), valor)
            self.assertEqual(self.estado(self.dois, 2), "aceito")

    def test_botao_geral_vale_sobre_todos(self):
        self.um.pedir_trabalho(1)
        self.dois.pedir_trabalho(2)
        self.rodar({**LIGADOS, "FABRICA_AGENTES": "desligada"})
        self.assertEqual(self.um.efeitos + self.dois.efeitos, [])

    def test_o_seguinte_fica_na_fila_e_entra_quando_o_primeiro_sai(self):
        self.um.issue(9).issue(3)
        self.um.etiquetar(9, "agent:implement").etiquetar(3, "agent:implement")
        self.rodar()
        self.assertEqual((self.estado(self.um, 9), self.estado(self.um, 3)), ("aceito", "fila"))
        self.assertIn("Na fila", self.um.respostas(3)[0])
        self.um.issues[9]["state"] = "closed"
        self.rodar()
        self.assertEqual((self.estado(self.um, 9), self.estado(self.um, 3)), ("cancelado", "aceito"))

    def test_trabalho_ja_comecado_ocupa_a_vaga(self):
        self.um.issue(1).etiquetar(1, "agent:in-progress")
        self.um.pedir_trabalho(2)
        self.rodar()
        self.assertEqual(self.estado(self.um, 2), "fila")

    def test_as_vagas_vem_da_lista(self):
        for numero in (1, 2, 3):
            self.um.pedir_trabalho(numero)
        self.rodar(lista={UM: {"agente": {"botao": "BOTAO_UM", "vagas": 2}}})
        self.assertEqual([self.estado(self.um, n) for n in (1, 2, 3)], ["aceito", "aceito", "fila"])

    def test_tirar_a_etiqueta_antes_do_comeco_cancela(self):
        self.um.pedir_trabalho(1)
        self.um.pedir_trabalho(2)
        self.rodar()
        self.um.etiquetar(2, "agent:implement", por=False)
        self.um.etiquetar(1, "agent:implement", por=False)
        self.rodar()
        self.assertEqual((self.estado(self.um, 1), self.estado(self.um, 2)), ("cancelado", "cancelado"))
        self.assertEqual([self.um.issues[n]["labels"] for n in (1, 2)], [[], []])

    def test_depois_do_comeco_tirar_a_etiqueta_nao_cancela(self):
        self.um.pedir_trabalho(1)
        self.rodar()
        self.um.etiquetar(1, "agent:in-progress").etiquetar(1, "agent:implement", por=False)
        self.um.etiquetar(1, "agent:in-progress", por=False)
        self.rodar()
        self.assertEqual(self.estado(self.um, 1), "aceito")
        self.assertEqual(self.um.issues[1]["labels"], [])

    def test_pedido_repetido_usa_o_mesmo_comentario(self):
        self.um.pedir_trabalho(1)
        self.rodar()
        feitos = len(self.um.efeitos)
        self.rodar()
        self.um.etiquetar(1, "agent:implement")
        self.rodar()
        self.assertEqual(len(self.um.efeitos), feitos)
        self.um.etiquetar(1, "agent:implement", por=False)
        self.rodar()
        self.um.etiquetar(1, "agent:implement")
        self.rodar()
        self.assertEqual(self.estado(self.um, 1), "aceito")

    def test_ronda_que_caiu_no_meio_nao_repete(self):
        for corte in range(4):
            self.um.pedir_trabalho(1)
            self.um.pedir_trabalho(2)
            for _ in range(corte):
                self.um.interromper_apos_gravar()
                with self.assertRaises(Interrompido):
                    self.rodar()
            self.rodar()
            self.assertEqual((self.estado(self.um, 1), self.estado(self.um, 2)), ("aceito", "fila"), corte)

    def test_comentario_de_estranho_nao_vale_como_resposta(self):
        self.um.pedir_trabalho(1)
        falso = {"id": 99, "author_association": "NONE", "body": "<!-- fabrica:pedido aceito -->\nx"}
        self.um.comentarios[1].append(falso)
        self.rodar()
        self.assertEqual(len(self.um.respostas(1)), 2)
        self.assertEqual(self.um.respostas(1)[0], falso["body"])

    def test_falha_num_repo_nao_para_os_outros(self):
        self.um.pedir_trabalho(1)
        self.dois.pedir_trabalho(2)
        self.um._falha = ErroDoGitHub("o GitHub respondeu 500 a issues")
        saida = self.rodar()
        self.assertEqual(self.falhas, 1)
        self.assertIn("::warning::dono/um", saida)
        self.assertEqual(self.estado(self.dois, 2), "aceito")

    def test_outro_repositorio_pede_so_a_entrada_e_o_botao(self):
        tres = Repo("dono/tres").pedir_trabalho(1)
        GitHubSimulado(self.fabrica, tres)
        self.rodar(
            {"FABRICA_AGENTES": "ligada", "NOVO": "ligada"},
            {"dono/tres": {"agente": {"botao": "NOVO", "vagas": 1}}},
        )
        self.assertEqual(self.estado(tres, 1), "aceito")


class Central(unittest.TestCase):
    def test_o_perpetualminer_esta_na_lista_com_botao_proprio(self):
        agentes = [dados["agente"] for dados in ler_lista()["repos"].values() if "agente" in dados]
        self.assertIn({"botao": "FABRICA_AGENTE_PERPETUALMINER", "vagas": 1}, agentes)
        self.assertEqual(len({a["botao"] for a in agentes}), len(agentes))

    def test_a_ronda_agendada_entrega_os_botoes(self):
        fluxo = Path(__file__).resolve().parents[2] / ".github/workflows/agent-promote-queued.yml"
        texto = fluxo.read_text(encoding="utf-8")
        for trecho in ("VARIAVEIS: ${{ toJSON(vars) }}", "python3 -m scripts.fabrica.ronda"):
            self.assertIn(trecho, texto)


if __name__ == "__main__":
    unittest.main()
