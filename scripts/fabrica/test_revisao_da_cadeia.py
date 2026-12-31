import unittest
from unittest.mock import patch

from scripts.fabrica import cadeia, divisao, spec_do_mapa
from scripts.fabrica.test_cadeia import Rede
from scripts.fabrica.test_divisao import GitHub

URL = "https://github.com/d/r/issues/"


def montar(corpo, citadas):
    def filha(n):
        origem = f"{URL}{n}#issuecomment-{n}"
        return dict(numero=n, titulo=f"F{n}", body="", comentarios=[dict(origem=origem, texto=f"Resposta {n}.")])

    mapa = dict(numero=1, titulo="Mapa", body="## Decisions so far\n\n" + corpo, comentarios=[])
    citacoes = [dict(origem=f"{URL}{n}#issuecomment-{n}", trecho=f"Resposta {n}.", sintese="Feito.") for n in citadas]
    texto = dict(
        problema="P",
        solucao="S",
        historias=["Como autor, quero ler para revisar."],
        decisoes=citacoes,
        testes=citacoes,
        costuras=[dict(proposta="Pela API")],
        fora_do_escopo="Nada",
        notas="N",
        perguntas_dono=[],
        perguntas_chief=[],
    )
    return spec_do_mapa.montar("d/r", dict(mapa=mapa, filhas=[filha(2), filha(3)]), texto)


class DecisaoDoMapaNaoSome(unittest.TestCase):
    def test_decisao_omitida_vira_pergunta(self):
        _, perguntas = montar("- Nunca publicar sem aceite #3\n- Usar fila #2\n", [2])
        self.assertIn("«Nunca publicar sem aceite #3»", perguntas)
        self.assertNotIn("Usar fila #2", perguntas)

    def test_duas_linhas_da_mesma_fonte_nao_se_escondem(self):
        _, perguntas = montar("- Nunca publicar #2\n- Usar fila #2\n- Guardar #3\n", [2, 3])
        self.assertIn("«Nunca publicar #2»", perguntas)
        self.assertIn("«Usar fila #2»", perguntas)
        self.assertNotIn("Guardar", perguntas)

    def test_linha_com_duas_fontes_exige_as_duas(self):
        _, perguntas = montar("- Publicar pela fila #2 #3\n", [2])
        self.assertIn("«Publicar pela fila #2 #3»", perguntas)

    def test_decisao_citada_por_endereco_tambem_vira_pergunta(self):
        for linha in (f"Nunca publicar {URL}3", f"Nunca publicar #3 {URL}3"):
            with self.subTest(linha=linha):
                _, perguntas = montar(f"- {linha}\n- Usar fila #2\n", [2])
                self.assertIn(f"«{linha}»", perguntas)


class RefsMescladaEFechadaLibera(unittest.TestCase):
    def preparar(self):
        gh = GitHub()
        gh.confirmar()
        gh.dividir()
        gh.recursos["issues/3"].update(state="closed", state_reason="completed", closed_at="2026-12-30T09:54:43Z")
        rota = "https://api.github.com/repos/dono/repo/pulls/9"
        ref = {"number": 9, "pull_request": {"url": rota}}
        gh.recursos["issues/3/timeline"] = [{"event": "cross-referenced", "source": {"issue": ref}}]
        casa = {"full_name": gh.repositorio}
        gh.recursos["pulls/9"] = {
            "number": 9,
            "merged_at": "2026-12-30T09:50:00Z",
            "head": {"repo": casa, "ref": "agent/issue-3-99"},
            "base": {"repo": casa, "ref": "main"},
            "body": "Refs #3\n\nBuilt unattended by [this run](https://github.com/dono/repo/actions/runs/99).",
        }
        return gh

    def livre(self, gh):
        evento = {"createdAt": "2026-12-30T09:54:43Z", "closer": None}
        fechamento = {"repository": {"issue": {"timelineItems": {"nodes": [evento]}}}}

        def graphql(consulta, dados):
            return fechamento if "ClosedEvent" in consulta else GitHub.graphql(gh, consulta, dados)

        with patch.object(gh, "graphql", side_effect=graphql):
            return divisao.livre(gh, gh.recursos["issues/4"]["body"], 4)

    def test_dependente_anda_depois_da_pr_mesclada_e_do_fechamento_do_dono(self):
        self.assertTrue(self.livre(self.preparar()))

    def test_outra_pr_ou_fechamento_incompleto_nao_libera(self):
        for rota, mudanca in (
            ("pulls/9", dict(merged_at=None)),
            ("pulls/9", dict(body="Refs #3")),
            ("pulls/9", dict(head={"repo": {"full_name": "dono/repo"}, "ref": "agent/issue-30-99"})),
            ("issues/3", dict(state="open")),
            ("issues/3", dict(state_reason="not_planned")),
        ):
            gh = self.preparar()
            gh.recursos[rota].update(mudanca)
            with self.subTest(mudanca=mudanca):
                self.assertFalse(self.livre(gh))


class MarcasTemUmaDefinicao(unittest.TestCase):
    def test_a_cadeia_le_as_marcas_de_quem_as_escreve(self):
        api = Rede()
        with (
            patch.object(spec_do_mapa, "marca", wraps=spec_do_mapa.marca) as da_spec,
            patch.object(divisao, "marca_da_tarefa", wraps=divisao.marca_da_tarefa) as da_tarefa,
        ):
            self.assertIsNotNone(cadeia.arvore(api, 3))
        da_spec.assert_any_call(1)
        self.assertIn(1, [chamada.args[2] for chamada in da_tarefa.call_args_list])


if __name__ == "__main__":
    unittest.main()
