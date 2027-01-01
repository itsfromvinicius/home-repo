import json
import subprocess
import tempfile
from pathlib import Path
from textwrap import dedent
import unittest
from unittest.mock import patch

from scripts.fabrica import entrada, estado, fila, porteiro
from scripts.fabrica.test_etapa import exemplo
from scripts.fabrica.test_fluxos_dos_agentes import RAIZ, jobs
from scripts.fabrica import test_lote_etapas


class Research(unittest.TestCase):
    def test_cinco_entradas_uma_reserva_e_filas_independentes(self):
        roteador = (RAIZ / ".github/workflows" / estado.FLUXO).read_text()
        self.assertIn("uses: ./.github/workflows/agent-etapa.yml", roteador)
        self.assertNotIn("secrets: inherit", roteador)
        self.assertIn(estado.FLUXO, entrada.fluxos_da_casa())
        for nome in ("explore", "research", "triage", "prototype", "benchmark"):
            marca = "agent:" + nome
            self.assertIn(marca, estado.ESTADOS)
            self.assertIn(marca, porteiro.DE_ISSUE)
            self.assertIn(f"agent-{nome}.yml", entrada.fluxos_da_casa())
            self.assertIn(f'"{marca}"', roteador)
        texto, partes = jobs("etapa")
        self.assertIn("github.event.label.name", texto.split("jobs:")[0])
        self.assertIn("group: fabrica-reserva-etapa", partes["liberar"])
        self.assertNotIn("group: fabrica-reserva-etapa", partes["explore"])

    def test_primeiro_pedido_direto_sem_explore(self):
        fluxo, partes = jobs("promote-queued")
        self.assertIn("schedule:", fluxo)
        antes = partes["etapas"].split("- name: Retomar uma etapa")[0]
        self.assertIn("github.event_name == 'schedule'", antes)
        self.assertNotIn("github.event.label", antes)
        passo = antes.partition("- name: Preparar as etiquetas das etapas")[2]
        self.assertIn("run: |", passo)
        comando = dedent(passo.split("run: |")[1])
        falso = """
gh() {
  case "$1 $2" in
    "api repos/org/projeto/labels/"*) grep -qx "${2##*/}" instalada ;;
    "label create") echo "$3" >> instalada ;;
    *) exit 2 ;;
  esac
}
"""
        with tempfile.TemporaryDirectory() as pasta:
            tabela = "scripts/fabrica/etapas.json"
            comando = comando.replace(tabela, str(estado.TABELA))
            for _ in range(2):
                subprocess.run(
                    ["bash", "-ec", falso + comando], cwd=pasta, env={"GITHUB_REPOSITORY": "org/projeto"}, check=True
                )
            self.assertCountEqual((Path(pasta) / "instalada").read_text().splitlines(), estado.ETAPAS)

    def test_pesquisa_nao_ocupa_vaga_de_implementacao(self):
        for marca in ("agent:research", "agent:research-queued", "agent:explore-queued"):
            eventos = [{"event": "labeled", "label": {"name": n}} for n in (marca, estado.ATIVA)]
            self.assertFalse(fila.implementacao_ativa(eventos))

    def test_tipo_incorreto_recusa_antes_do_modelo(self):
        for tipo in ("research", "prototype", "benchmark", "grilling"):
            item = {"labels": [{"name": "agent:explore"}, {"name": "wayfinder:" + tipo}]}
            destino = "entrevista com o dono, fora da Fábrica" if tipo == "grilling" else "agent:" + tipo
            self.assertEqual(entrada.destino(item, "agent:explore"), destino)
            for marca in (estado.ATIVA, estado.BLOQUEIO, estado.PESSOA, "agent:implement"):
                self.assertIsNone(
                    entrada.destino(dict(item, labels=item["labels"] + [{"name": marca}]), "agent:explore")
                )

    def test_releitura_descarta_pedido_retirado_e_recusa_rota_diferente_sem_ler_conteudo(self):
        itens = {
            1: [],
            2: ["agent:explore"],
            3: ["agent:research", "wayfinder:benchmark"],
            4: ["agent:research", "wayfinder:triage"],
        }

        def reler(rota):
            numero = int(rota.rsplit("/", 1)[1])
            return dict(number=numero, state="open", labels=[dict(name=m) for m in itens[numero]])

        with (
            patch.object(entrada, "candidatas", return_value=itens),
            patch.object(entrada, "gh", side_effect=reler),
            patch.object(entrada, "livre", return_value=True),
            patch.object(entrada, "entregue", return_value=False),
            patch.object(entrada, "ler_issue", return_value={"body": "privado"}) as ler,
        ):
            pedidos = list(entrada.pedidos_livres("a/b", "agent:research"))
            self.assertEqual(pedidos, [("agent:benchmark", {"number": 3}), ("agent:triage", {"number": 4})])
            ler.assert_not_called()

    def test_recusa_antes_de_reservar_sem_entregar_nada_ao_modelo(self):
        item = {"number": 12, "state": "open", "labels": [{"name": "agent:explore"}, {"name": "wayfinder:research"}]}
        with (
            patch.object(entrada, "candidatas", return_value=[12]),
            patch.object(entrada, "gh", return_value=item),
            patch.object(entrada, "livre", return_value=True),
            patch.object(entrada, "ler_issue") as ler,
            tempfile.TemporaryDirectory() as pasta,
        ):
            env = dict(GITHUB_REPOSITORY="a/b", ETAPA="agent:explore", GITHUB_OUTPUT=pasta + "/out")
            with patch.object(entrada, "Path", side_effect=lambda nome: Path(nome.replace("/tmp/explore", pasta))):
                entrada.lote(env)
            ler.assert_not_called()
            self.assertEqual(json.loads(Path(pasta, "issues.json").read_text()), [])
            trecho = jobs("etapa")[1]["liberar"].split("entrada lote\n")[1].split('numbers="')[0]
            comando = 'gh() { echo "$*"; }\npython3() { echo "$*"; }\n' + dedent(trecho.replace("/tmp/explore", pasta))
            saida = subprocess.check_output(["bash", "-ec", comando], text=True, env=env)
            self.assertIn("issue comment 12 --body A etiqueta agent:explore", saida)
            self.assertIn("agent:research", saida)
            self.assertIn("retirar agent:explore", saida)
            self.assertNotIn("agent:in-progress", saida)

    def test_nao_gasta_outra_sessao_se_o_ramo_exato_ja_existe(self):
        item = {"number": 12, "state": "open", "labels": [{"name": "agent:research"}]}
        with (
            patch.object(entrada, "candidatas", return_value=[12]),
            patch.object(entrada, "livre", return_value=True),
            patch.object(entrada, "ler_issue", return_value=item) as ler,
            patch.object(
                entrada,
                "gh",
                side_effect=[item, [{"ref": "refs/heads/etapa/12"}], item, [{"ref": "refs/heads/etapa/123"}]],
            ),
        ):
            self.assertEqual(list(entrada.pedidos_livres("a/b", "agent:research")), [])
            ler.assert_not_called()
            self.assertEqual(list(entrada.pedidos_livres("a/b", "agent:research")), [("agent:research", item)])

    def test_so_publica_versao_reservada_sem_pendencia(self):
        item = {"title": "Pedido", "comments": []}
        env = dict(NUMERO="12", GITHUB_REPOSITORY="a/b", VERSOES=json.dumps({12: entrada.versao(item)}))
        atual = {"state": "open", "labels": [{"name": estado.ATIVA}]}
        with (
            patch.object(entrada, "gh", return_value=atual),
            patch.object(entrada, "ler_issue", return_value=item),
            patch.object(entrada, "livre", return_value=True) as livre,
        ):
            entrada.vigente(env)
            for tipo in ("benchmark", "triage"):
                with (
                    self.subTest(tipo=tipo),
                    patch.dict(atual, labels=[dict(name=estado.ATIVA), dict(name="wayfinder:" + tipo)]),
                ):
                    self.assertRaisesRegex(
                        SystemExit, "tipo do ticket mudou", entrada.vigente, dict(env, ETAPA="agent:research")
                    )
                    entrada.vigente(dict(env, ETAPA="agent:" + tipo))
            atual["labels"].append({"name": "wayfinder:prototype"})
            entrada.vigente(env)
            for saida in (":easy-call:", ":step:42", ":research:", ":duplicate:42"):
                with self.subTest(saida=saida), self.assertRaises(SystemExit):
                    entrada.vigente(dict(env, SAIDA=saida))
            for saida in (":step:", "quota::", "failed:blocked:", "agent:blocked:", "human:blocked:"):
                with self.subTest(saida=saida):
                    entrada.vigente(dict(env, SAIDA=saida))
            atual["labels"].pop()
            livre.return_value = False
            with self.assertRaises(SystemExit):
                entrada.vigente(env)
            livre.return_value = True
            item["comments"].append("mudou")
            with self.assertRaises(SystemExit):
                entrada.vigente(env)
            item["comments"].clear()
            atual["labels"].append({"name": estado.PESSOA})
            with self.assertRaises(SystemExit):
                entrada.vigente(env)

    def test_cota_nao_troca_etapa_nem_chama_implementacao(self):
        caso = test_lote_etapas.Lote()
        self.addCleanup(caso.doCleanups)
        caso.setUp()
        caso.ambiente["ETAPA"] = "agent:research"
        pesquisa = dict(exemplo(), material={"texto": "# Nota"})
        caso.plano.write_text(
            json.dumps(
                {
                    "issues": [
                        dict(number=11, tag="blocked", stop="quota", reset=1800000000, comment="Sem cota"),
                        pesquisa,
                    ]
                }
            )
        )
        feito = caso.passo("Validate each result")
        self.assertEqual(feito.returncode, 0, feito.stderr)
        parada, pronta = json.loads(caso.plano.read_text())["issues"]
        self.assertEqual((parada["stop"], parada["reset"]), ("quota", 1800000000))
        self.assertEqual(pronta, pesquisa)
        self.assertIn("cota", feito.stdout)
        self.assertIn('scripts.fabrica.cota_etapa "$n"', caso.partes["apply"])

    def test_publicador_nao_aceita_versoes_omitidas(self):
        caso = test_lote_etapas.Lote()
        self.addCleanup(caso.doCleanups)
        caso.setUp()
        caso.ambiente.update(ETAPA="agent:research", BATCH="[12]", VERSOES="")
        caso.plano.write_text(json.dumps({"issues": [exemplo()]}))
        feito = caso.passo("Apply the plan")
        self.assertNotEqual(feito.returncode, 0)
        self.assertIn("VERSOES", feito.stderr)
        self.assertFalse((caso.raiz / "pedidos").exists())

    def test_publicador_rejeita_saida_de_outra_etapa(self):
        caso = test_lote_etapas.Lote()
        self.addCleanup(caso.doCleanups)
        caso.setUp()
        caso.ambiente.update(ETAPA="agent:research", BATCH="[12]")
        for item in (exemplo("prototype"), {"number": 12, "tag": "easy-call", "comment": "ok"}):
            caso.plano.write_text(json.dumps({"issues": [item]}))
            self.assertNotEqual(caso.passo("Check the plan").returncode, 0)
