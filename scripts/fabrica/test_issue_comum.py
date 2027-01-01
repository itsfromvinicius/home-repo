import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.fabrica import divisao, escopo_spec, tickets
from scripts.fabrica.entrega import Recusa
from scripts.fabrica.test_divisao import COMENTARIOS, DONO, FILHAS, LISTA, PAI, PLANO, SPEC, GitHub
from scripts.freios.registro_da_pr import grave

CORPO = """## Como é hoje
A Fábrica recusa a issue.

## Pronto quando
- [ ] Posso responder no celular.
- [ ] Vejo o histórico
  das respostas.

## Notas
- Não é critério.
"""
BOT = {"id": 41898282, "login": "github-actions[bot]"}
ROTULOS = PAI + "/labels"
PESSOA = "needs-a-human"


class Comum(GitHub):
    def __init__(self, corpo=CORPO, autor=DONO):
        super().__init__(corpo)
        self.recursos[PAI].update(title="Responder", user=autor)

    def _pela_api(self, metodo, rota, corpo):
        etiquetas = self.recursos[PAI]["labels"]
        if metodo == "POST" and rota == ROTULOS:
            etiquetas.extend({"name": n} for n in corpo["labels"])
        elif metodo == "DELETE" and rota.startswith(ROTULOS + "/"):
            nome = rota.rsplit("/", 1)[1].replace("%3A", ":")
            self.recursos[PAI]["labels"] = [e for e in etiquetas if e["name"] != nome]
        else:
            return super()._pela_api(metodo, rota, corpo)

    def etiquetas(self):
        return {e["name"] for e in self.recursos[PAI]["labels"]}

    def rodar(self, plano=PLANO):
        gh = self
        gh.recursos[PAI]["labels"].append({"name": divisao.ETIQUETA})
        evento = {"action": "labeled", "label": {"name": divisao.ETIQUETA}, "issue": gh.recursos[PAI], "sender": DONO}
        with tempfile.TemporaryDirectory() as pasta, patch.object(tickets.entrada, "execucoes_de_hoje", return_value=1):
            arquivo = Path(pasta, "evento.json")
            arquivo.write_text(json.dumps(evento), encoding="utf-8")
            env = {
                "GITHUB_EVENT_PATH": str(arquivo),
                "RUNNER_TEMP": pasta,
                "GITHUB_RUN_ATTEMPT": "1",
                "GITHUB_RUN_ID": "789",
                "GITHUB_REPOSITORY": gh.repositorio,
                "GITHUB_OUTPUT": str(Path(pasta, "saida")),
                "FABRICA_AGENTES": "ligada",
                "FABRICA_DIVISAO": "ligada",
            }
            tickets.rodar(env, gh, "preparar")
            pedido = Path(pasta, "pedido.txt")
            texto = pedido.read_text(encoding="utf-8") if pedido.exists() else None
            if texto:
                Path(pasta, "resposta.json").write_text(json.dumps(plano), encoding="utf-8")
            tickets.rodar(env, gh, "publicar")
        return texto

    def ultimo(self):
        return self.recursos[COMENTARIOS][-1]["body"]


class IssueComum(unittest.TestCase):
    def test_pergunta_com_needs_a_human_e_depois_do_sim_divide(self):
        for autor in (DONO, BOT):
            with self.subTest(autor=autor["login"]):
                gh = Comum(autor=autor)
                self.assertIsNone(gh.rodar())
                self.assertEqual(gh.etiquetas(), {PESSOA})
                self.assertIn("São 2 critérios de pronto", gh.ultimo())
                self.assertIn(escopo_spec.confirmacao(gh.recursos[PAI]), gh.ultimo())
                gh.confirmar()
                pedido = gh.rodar()
                dados = json.loads(pedido.rsplit("\n", 1)[1])
                self.assertEqual(
                    dados["criterios_de_pronto"],
                    ["Posso responder no celular.", "Vejo o histórico das respostas."],
                )
                self.assertEqual(gh.etiquetas(), set())
                self.assertEqual([i["number"] for i in gh.recursos[FILHAS]], [3, 4])
                self.assertIn("Responder #2 · Critérios: 1\n", gh.recursos["issues/3"]["body"])
                self.assertIsNone(gh.rodar())
                self.assertEqual(len(gh.recursos[LISTA]), 3)

    def test_filha_de_issue_comum_e_liberada_para_construir(self):
        gh = Comum()
        gh.confirmar()
        gh.rodar()
        self.assertTrue(divisao.livre(gh, gh.recursos["issues/3"]["body"], 3))

    def test_sem_pedido_ou_criterios_pergunta_ao_dono(self):
        for corpo, trecho in [
            ("Quero responder.", "Quais são os critérios de pronto?"),
            ("Quero.\n\n## Pronto quando\nlogo mais", "Quais são os critérios de pronto?"),
            ("## Pronto quando\n- [ ] Salva.", "Qual é o pedido?"),
            (None, "Quais são os critérios de pronto?"),
        ]:
            with self.subTest(corpo=corpo):
                gh = Comum(corpo)
                self.assertIsNone(gh.rodar())
                self.assertIn(trecho, gh.ultimo())
                self.assertEqual(gh.etiquetas(), {PESSOA})
                self.assertEqual(len(gh.recursos[LISTA]), 1)

    def test_modelo_sem_contexto_pergunta_ao_dono(self):
        gh = Comum()
        gh.confirmar()
        gh.rodar(plano=[])
        self.assertIn("Que decisão falta?", gh.ultimo())
        self.assertEqual(gh.etiquetas(), {PESSOA})
        self.assertEqual(len(gh.recursos[LISTA]), 1)

    def test_tarefas_que_ja_existem_viram_pergunta_ao_dono_so_na_issue_comum(self):
        for corpo, esperadas in [(CORPO, {PESSOA}), (SPEC, set())]:
            with self.subTest(esperadas=esperadas):
                a_mao = Comum(corpo)
                a_mao.confirmar()
                a_mao.recursos[FILHAS].append({"number": 9})
                self.assertIsNone(a_mao.rodar())
                self.assertIn("A spec já tem tarefas.", a_mao.ultimo())
                self.assertEqual(a_mao.etiquetas(), esperadas)
                editada = Comum(corpo)
                editada.confirmar()
                editada.rodar()
                editada.recursos[PAI]["title"] = "Responder já"
                editada.confirmar()
                self.assertIsNone(editada.rodar())
                self.assertIn("Já há uma divisão de outra versão.", editada.ultimo())
                self.assertEqual(editada.etiquetas(), esperadas)

    def test_cobertura_e_limite_de_fatias_continuam(self):
        for plano, trecho in [(PLANO[:1], "Faltou (2)"), (PLANO * 51, "no máximo 100")]:
            gh = Comum()
            gh.confirmar()
            gh.rodar(plano=plano)
            self.assertIn(trecho, gh.ultimo())
            self.assertEqual(len(gh.recursos[LISTA]), 1)

    def test_versao_editada_pede_novo_sim(self):
        gh = Comum()
        gh.confirmar()
        gh.recursos[PAI]["body"] += "\nMais."
        self.assertIsNone(gh.rodar())
        self.assertEqual(len(gh.recursos[LISTA]), 1)

    def test_autor_que_nao_e_dono_nem_fabrica_e_recusado(self):
        outro = {"id": 7, "login": "colega"}
        for autor in (outro, {**BOT, "id": 1}, {**DONO, "id": 1}):
            with self.subTest(autor=autor):
                gh = Comum(autor=autor)
                gh.recursos["collaborators/colega/permission"] = {"user": outro, "permission": "admin"}
                gh.confirmar()
                self.assertIsNone(gh.rodar())
                self.assertIn("dono ou pela conta da Fábrica", gh.ultimo())
                self.assertEqual(gh.etiquetas(), set())

    def test_mapa_filha_e_tarefa_ja_dividida_sao_recusados(self):
        mapa = Comum()
        mapa.recursos[PAI]["labels"].append({"name": "wayfinder:map"})
        filha = Comum()
        filha.recursos[PAI]["parent_issue_url"] = "https://api.github.com/repos/dono/repo/issues/1"
        tarefa = Comum(CORPO + "\n" + divisao.marca_da_tarefa(9, "a" * 64, 1))
        for gh, trecho in [(mapa, "é um mapa"), (filha, "já é filha"), (tarefa, "já é filha")]:
            with self.subTest(trecho=trecho):
                gh.confirmar()
                with self.assertRaisesRegex(Recusa, trecho):
                    gh.dividir()
                self.assertFalse(gh.efeitos)

    def test_criterios_sao_so_os_itens_da_secao_com_as_continuacoes(self):
        corpo = "Pedido:\n- solto\n\n## Pronto quando\n- Um.\n- Dois.\n- Três\n continua\n\taqui.\nnota solta"
        self.assertEqual(escopo_spec.historias({"body": corpo}), ["Um.", "Dois.", "Três continua aqui."])

    def test_criterio_sob_subtitulo_ou_depois_de_codigo_tambem_precisa_de_tarefa(self):
        secao = "Quero.\n\n## Pronto quando\n- Um."
        for meio, esperados in [
            ("\n### Celular\n- Dois.\n### Critérios\n- Três.", ["Um.", "Dois.", "Três."]),
            ("\n```sh\n# comentário\n- saída\n~~~\n```sh\n```\n- Dois.", ["Um.", "Dois."]),
            ("\n```\n~~~\n- saída\n```\n- Dois.", ["Um.", "Dois."]),
            ("\n## Critérios\n- Dois.\n### Notas\n- Três.", ["Um.", "Dois.", "Três."]),
            ("\n# Notas\n- solto", ["Um."]),
        ]:
            with self.subTest(meio=meio):
                corpo = f"{secao}{meio}\n\n## Notas\n- Não é critério."
                self.assertEqual(escopo_spec.historias({"body": corpo}), esperados)
        gh = Comum(CORPO.replace("## Notas", "### Notas"))
        gh.confirmar()
        gh.rodar()
        self.assertIn("Faltou (3): Não é critério.", gh.ultimo())

    def test_secao_dentro_de_codigo_e_so_exemplo(self):
        corpo = "Quero.\n\n```\n## Pronto quando\n- Exemplo.\n```\n"
        gh = Comum(corpo)
        gh.rodar()
        self.assertIn("Quais são os critérios de pronto?", gh.ultimo())
        self.assertEqual(escopo_spec.historias({"body": f"{corpo}## Pronto quando\n- Um."}), ["Um."])

    def test_marca_de_mapa_sozinha_nao_e_issue_comum(self):
        for corpo in (
            "Texto\n<!-- spec-do-mapa:1 -->",
            "# Especificação · 1\nTexto",
            "Saiu do mapa [A](x).\nTexto",
        ):
            with self.subTest(corpo=corpo):
                gh = Comum(corpo)
                with self.assertRaisesRegex(Recusa, "formato de spec"):
                    gh.dividir()

    def test_as_travas_da_divisao_moram_em_arquivo_que_exige_prova_completa(self):
        for trava in (divisao.comum, divisao.conferir_forma, divisao.autoria, divisao.ler):
            with self.subTest(trava=trava.__name__):
                self.assertTrue(grave([trava.__module__.replace(".", "/") + ".py"]))

    def test_outras_etiquetas_nao_fazem_da_issue_um_mapa(self):
        for nome in ("bug", "zzz"):
            gh = Comum()
            gh.recursos[PAI]["labels"].append({"name": nome})
            gh.confirmar()
            gh.dividir()
            self.assertEqual(len(gh.recursos[LISTA]), 3)

    def test_pedido_ao_modelo_mantem_os_acentos(self):
        gh = Comum()
        gh.confirmar()
        self.assertIn("Vejo o histórico das respostas.", gh.rodar())

    def test_spec_de_mapa_sem_sim_nao_ganha_needs_a_human(self):
        gh = GitHub()
        with self.assertRaises(Recusa) as erro:
            gh.dividir()
        self.assertIs(type(erro.exception), Recusa)


if __name__ == "__main__":
    unittest.main()
