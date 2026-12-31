import json
import subprocess
import tempfile
from pathlib import Path
from textwrap import dedent
import unittest
from unittest.mock import patch

from scripts.fabrica import entrada, estado, fila, pesquisa, porteiro
from scripts.fabrica.test_etapa import exemplo
from scripts.fabrica.test_fluxos_dos_agentes import RAIZ, jobs
from scripts.fabrica import test_lote_etapas


class Research(unittest.TestCase):
    def test_duas_entradas_uma_reserva_e_filas_independentes(self):
        for nome in ("explore", "research"):
            marca = "agent:" + nome
            self.assertIn(marca, estado.ESTADOS)
            self.assertIn(marca, porteiro.DE_ISSUE)
            self.assertIn(f"agent-{nome}.yml", entrada.fluxos_da_casa())
            texto = (RAIZ / f".github/workflows/agent-{nome}.yml").read_text()
            self.assertIn("uses: ./.github/workflows/agent-etapa.yml", texto)
            self.assertIn(f"github.event.label.name == '{marca}'", texto)
            self.assertNotIn("secrets: inherit", texto)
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
        passo = antes.partition("- name: Preparar a etiqueta de pesquisa")[2]
        self.assertIn("run: |", passo)
        comando = dedent(passo.split("run: |")[1])
        falso = """
gh() {
  case "$1 $2" in
    "api repos/org/projeto/labels/agent:research") test -f instalada ;;
    "label create") test "$3" = agent:research && echo "$3" >> instalada ;;
    *) exit 2 ;;
  esac
}
"""
        with tempfile.TemporaryDirectory() as pasta:
            for _ in range(2):
                subprocess.run(
                    ["bash", "-ec", falso + comando], cwd=pasta, env={"GITHUB_REPOSITORY": "org/projeto"}, check=True
                )
            self.assertEqual((Path(pasta) / "instalada").read_text().splitlines(), ["agent:research"])

    def test_pesquisa_nao_ocupa_vaga_de_implementacao(self):
        for marca in ("agent:research", "agent:research-queued", "agent:explore-queued"):
            eventos = [{"event": "labeled", "label": {"name": n}} for n in (marca, estado.ATIVA)]
            self.assertFalse(fila.implementacao_ativa(eventos))

    def test_triagem_separa_pesquisa_sem_parar_etapas_antigas(self):
        for tipo in ("research", "prototype", "benchmark", "grilling"):
            item = {"labels": [{"name": "agent:explore"}, {"name": "wayfinder:" + tipo}]}
            destino = "agent:research" if tipo == "research" else "agent:explore"
            self.assertEqual(entrada.destino(item, "agent:explore"), destino)
            for marca in (estado.ATIVA, estado.BLOQUEIO, estado.PESSOA, "agent:implement"):
                self.assertIsNone(
                    entrada.destino(dict(item, labels=item["labels"] + [{"name": marca}]), "agent:explore")
                )

    def test_etiqueta_errada_para_o_tipo_e_recusada_com_explicacao(self):
        tipos = (
            [],
            ["wayfinder:research"],
            ["wayfinder:prototype"],
            ["wayfinder:grilling"],
            ["wayfinder:map"],
            ["bug"],
        )

        def issue(rota):
            numero = int(rota[-1])
            marcas = [{"name": nome} for nome in ["agent:research", *tipos[numero]]]
            return {"number": numero, "state": "open", "labels": marcas}

        with tempfile.TemporaryDirectory() as pasta:
            saida = Path(pasta) / "saida"
            with (
                patch.object(entrada, "candidatas", return_value=range(len(tipos))),
                patch.object(entrada, "gh", side_effect=issue),
                patch.object(entrada, "livre", return_value=True),
                patch.object(entrada, "entregue", return_value=False),
                patch.object(entrada, "ler_issue", side_effect=lambda repo, numero: {"number": numero}),
                patch.object(entrada, "Path", lambda nome: Path(pasta) / Path(nome).name),
            ):
                entrada.lote(dict(GITHUB_REPOSITORY="a/b", ETAPA="agent:research", GITHUB_OUTPUT=str(saida)))
            lidos = json.loads((Path(pasta) / "issues.json").read_text())
            versoes = json.loads(saida.read_text().removeprefix("versoes="))
        self.assertEqual([um["number"] for um in lidos if um.get("refused")], [2, 3, 4])
        self.assertEqual(versoes["2"], entrada.versao({"number": 2}))
        self.assertIn("agent:explore", pesquisa.MOTIVOS["type"])
        self.assertEqual(pesquisa.motivo({"number": 2, "stop": "type"}, set()), "type")

    def test_recusa_de_tipo_chega_ao_ticket_como_comentario(self):
        caso = test_lote_etapas.Lote()
        self.addCleanup(caso.doCleanups)
        caso.setUp()
        caso.ambiente.update(ETAPA="agent:research", BATCH="[12]")
        caso.plano.write_text(json.dumps({"issues": [dict(number=12, tag="blocked", stop="type", comment="x")]}))
        self.assertEqual(caso.passo("Validate each result").returncode, 0)
        caso.lote(*json.loads(caso.plano.read_text())["issues"], exemplo() | {"number": 14})
        edicoes = (caso.raiz / "edicoes").read_text()
        self.assertIn("issue edit 12 --add-label agent:blocked", edicoes)
        self.assertIn("issue comment 12 --body Pesquisa interrompida: etiqueta errada para o tipo", edicoes)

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
        caso.plano.write_text(
            json.dumps(
                {
                    "issues": [
                        dict(number=11, tag="blocked", stop="quota", reset=1800000000, comment="Sem cota"),
                        exemplo(),
                    ]
                }
            )
        )
        feito = caso.passo("Validate each result")
        self.assertEqual(feito.returncode, 0, feito.stderr)
        parada, pronta = json.loads(caso.plano.read_text())["issues"]
        self.assertEqual((parada["stop"], parada["reset"]), ("quota", 1800000000))
        self.assertEqual(pronta, exemplo())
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
