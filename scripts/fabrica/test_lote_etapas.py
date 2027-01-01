import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from textwrap import dedent

from scripts.fabrica import entrada, etapa
from scripts.fabrica.test_entrega import FALSO
from scripts.fabrica.test_etapa import BASE, REPO, exemplo as material
from scripts.fabrica.test_fluxos_dos_agentes import jobs


def exemplo(tipo="benchmark"):
    return material(tipo)


CLIENTE = """
import json, sys, os
from pathlib import Path
raiz = Path(__file__).parent
if sys.argv[2] == 'comment' and "--body-file" in sys.argv and sys.argv[3] == os.getenv("RECUSAR"):
    sys.exit(1)
if sys.argv[2] == 'view':
    print('agent:in-progress')
    sys.exit()
if sys.argv[1] != 'api':
    with (raiz/'edicoes').open('a') as f:
        print(*sys.argv[1:], file=f)
    sys.exit()
rota = sys.argv[2].split('/', 3)[3]
if "--paginate" in sys.argv:
    print("[[]]")
    sys.exit()
if rota.startswith("collaborators/"):
    print(json.dumps({"permission":"write","user":{"id":1}}))
    sys.exit()
if rota.startswith("issues/") and rota.count("/") == 1 and "--input" not in sys.argv:
    labels = [{"name":"agent:in-progress"}]
    if (raiz/"prototipo").exists():
        labels.append({"name":"wayfinder:prototype"})
    print(json.dumps(dict(number=int(rota.split("/")[1]), state="open", labels=labels,
                          title="teste",body="",created_at="hoje",user={"id":1,"login":"teste"})))
    sys.exit()
dados = json.load(sys.stdin) if '--input' in sys.argv else {}
if rota == 'git/refs':
    ref = raiz/dados['ref'].split('/')[-1]
    if ref.exists():
        sys.exit(1)
    ref.write_text(dados['ref'])
if rota.startswith('git/ref/heads/'):
    print(json.dumps({'ref': (raiz/rota.split('/')[-1]).read_text()}))
else:
    with (raiz/'pedidos').open('a') as f:
        print(json.dumps([rota, dados]), file=f)
    print(json.dumps({'tree': {'sha':'base'}, 'sha':'novo', 'number':19}))
"""


class Lote(unittest.TestCase):
    def setUp(self):
        self.raiz = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.plano = self.raiz / "plan.json"
        self.fluxo, self.partes = jobs("explore")
        cliente = self.raiz / "gh"
        cliente.write_text(f"#!{sys.executable}\n" + CLIENTE)
        cliente.chmod(0o700)
        (self.raiz / "incoming").mkdir()
        self.ambiente = dict(
            PATH=f"{self.raiz}:{os.environ['PATH']}",
            PYTHONPATH=str(Path(etapa.__file__).parents[2]),
            RUN_URL="https://example.invalid",
            GH_REPO=REPO,
            RUNNER_TEMP=str(self.raiz),
            GITHUB_OUTPUT=str(self.raiz / "saida"),
            GITHUB_REPOSITORY=REPO,
            GITHUB_SHA=BASE,
            GITHUB_ACTIONS="true",
            GITHUB_JOB="apply",
        )

    def passo(self, nome):
        bloco = (
            self.fluxo.split("- name: " + nome + "\n")[1]
            .split("run: |\n")[1]
            .split("\n      - name:")[0]
            .split("\n  finish:")[0]
        )
        if nome == "Check the plan":
            (self.raiz / "incoming" / "plan.json").write_bytes(self.plano.read_bytes())
        raiz_dos_scripts = str(Path(etapa.__file__).parents[2])
        shell = dedent(bloco).replace("/tmp/", str(self.raiz) + "/").replace("/var/lib/fabrica-base", raiz_dos_scripts)
        return subprocess.run(["bash", "-e", "-c", shell], env=self.ambiente, capture_output=True, text=True)

    def lote(self, *itens):
        self.plano.write_text(json.dumps({"issues": itens}, ensure_ascii=False))
        self.ambiente.setdefault("ETAPA", "agent:" + next((i["kind"] for i in itens if "kind" in i), "explore"))
        self.ambiente["BATCH"] = json.dumps([i["number"] for i in itens])
        self.ambiente["VERSOES"] = json.dumps(
            {
                n: entrada.versao(dict(number=n, title="teste", body="", createdAt="hoje", comments=[]))
                for n in json.loads(self.ambiente["BATCH"])
            }
        )
        if "PLAN:" in self.partes["apply"]:
            self.ambiente["PLAN"] = self.plano.read_text()
        for nome in ("Hand the plan to the apply job", "Check the plan", "Apply the plan"):
            feito = self.passo(nome)
            self.assertEqual(feito.returncode, 0, feito.stderr)
        return [json.loads(linha) for linha in (self.raiz / "pedidos").read_text().splitlines()]

    def test_recusa_marcador_sem_reescrever_na_ida_e_na_volta(self):
        for nome in ("Hand the plan to the apply job", "Check the plan"):
            with self.subTest(nome=nome):
                item = exemplo()
                item["material"]["data"] = "Veredito: teste de amostra"
                bruto = json.dumps({"issues": [item]})
                self.plano.write_text(bruto)
                self.ambiente.update(BATCH="[12]", PLAN=bruto)
                feito = self.passo(nome)
                self.assertNotEqual(feito.returncode, 0)
                self.assertIn("reservado", feito.stdout + feito.stderr)
                self.assertEqual(self.plano.read_bytes(), bruto.encode())

    def test_triagem_bloqueada_nao_decide_nem_implementa(self):
        self.ambiente["ETAPA"] = "agent:triage"
        (self.raiz / "pedidos").touch()
        self.lote(dict(number=12, tag="blocked", comment="Sem acesso."))
        edicoes = (self.raiz / "edicoes").read_text()
        self.assertIn("issue edit 12 --add-label agent:blocked", edicoes)
        self.assertNotIn("issue edit 12 --add-label needs-a-human", edicoes)
        self.assertNotIn("issue edit 12 --add-label agent:implement", edicoes)
        self.assertTrue(
            (self.raiz / "comment.md").read_text().startswith("> *This was generated by AI during triage.*")
        )

    def test_repetida_nao_impede_a_seguinte(self):
        item = exemplo()
        self.lote(item)
        pedidos = self.lote(item, dict(exemplo(), number=14))
        rotas = [rota for rota, _ in pedidos]
        self.assertEqual(rotas.count("issues"), 0)
        self.assertEqual(rotas.count("issues/12/comments"), 1)
        self.assertEqual(rotas.count("issues/14/comments"), 1)
        self.assertEqual(rotas.count("git/refs"), 2)
        self.assertIn("issue edit 12 --add-label agent:blocked", (self.raiz / "edicoes").read_text())
        self.assertIn("issue edit 14 --remove-label agent:in-progress", (self.raiz / "edicoes").read_text())

    def test_recusa_nao_substitui_os_pedidos_anteriores(self):
        grupo = self.fluxo.split("concurrency:\n")[1].split("\n\n")[0]
        self.assertIn("cancel-in-progress: false", grupo)
        self.assertIn("queue: max", grupo)
        self.assertIn(
            "if: steps.liberar.outputs.liberado", self.fluxo.split("name: List the batch")[1].split("run:")[0]
        )

    def test_prototipo_interrompido_preserva_motivo_no_comentario(self):
        (self.raiz / "prototipo").touch()
        falha = dict(number=11, tag="blocked", stop="agent", comment="Etapa interrompida.")
        self.lote(falha, exemplo("prototype"))
        edicoes = (self.raiz / "edicoes").read_text()
        self.assertIn("issue comment 11 --body Pesquisa interrompida: agente sem resultado válido", edicoes)
        self.assertNotIn("reserva, pedido ou dependências mudaram", edicoes)

    def test_pesquisa_interrompida_nao_vai_ao_dono_nem_impede_a_pronta(self):
        falha = {"number": 11, "tag": "blocked", "stop": "timeout", "comment": "Pesquisa interrompida."}
        pedidos = self.lote(falha, exemplo())
        self.assertIn("issues/12/comments", [rota for rota, _ in pedidos])
        edicoes = (self.raiz / "edicoes").read_text()
        self.assertIn("issue edit 11 --add-label agent:blocked", edicoes)
        self.assertNotIn("issue edit 11 --add-label needs-a-human", edicoes)

    def test_foto_de_etapa_e_recusa_nao_contaminam_a_pesquisa_pronta(self):
        fotos = self.raiz / "evidence"
        fotos.mkdir()
        (fotos / "12-privada.png").write_bytes(b"foto")
        (fotos / "17-tela.png").write_bytes(b"\x89PNG\r\n\x1a\npublica")
        itens = [
            exemplo(),
            dict(exemplo(), number=13, comment="Veredito: indevido"),
            dict(exemplo(), number=14),
            dict(exemplo(), number=15, duplicate_of=13),
            {"number": 17, "tag": "easy-call", "comment": "Tela."},
        ]
        self.plano.write_text(json.dumps({"issues": itens}))
        feito = self.passo("Validate each result")
        self.assertEqual(feito.returncode, 0, feito.stderr)
        self.assertNotIn("indevido", feito.stdout + feito.stderr)
        prontos = json.loads(self.plano.read_text())["issues"]
        self.assertEqual(prontos[2], itens[2])
        self.assertEqual(prontos[4], itens[4])
        self.assertEqual(prontos[0], itens[0])
        for i in (1, 3):
            self.assertEqual(prontos[i]["tag"], "blocked")
            self.assertNotIn("duplicate_of", prontos[i])
            self.assertNotIn("material", prontos[i])
        self.assertEqual(["17-tela.png"], [p.name for p in (self.raiz / "checked-images").iterdir()])
        self.assertEqual(self.passo("Hand the plan to the apply job").returncode, 0)

    def test_misto_descarta_foto_publica_duas_etapas_e_isola_segredo(self):
        fotos = self.raiz / "evidence"
        fotos.mkdir()
        (fotos / "14-mock.png").write_bytes(b"foto")
        ruim = dict(exemplo(), number=13)
        ruim["material"]["data"] = FALSO
        itens = [exemplo("prototype"), ruim, dict(exemplo("prototype"), number=14)]
        self.plano.write_text(json.dumps({"issues": itens}))
        feito = self.passo("Validate each result")
        self.assertEqual(feito.returncode, 0, feito.stderr)
        self.assertIn("foto descartada", feito.stdout)
        self.assertIn("segredo", feito.stdout)
        self.assertNotIn(FALSO, feito.stdout + feito.stderr + self.plano.read_text())
        self.assertEqual(list((self.raiz / "checked-images").iterdir()), [])
        pedidos = self.lote(*json.loads(self.plano.read_text())["issues"])
        self.assertNotIn(FALSO, str(pedidos))
        refs = [dados["ref"] for rota, dados in pedidos if rota == "git/refs"]
        self.assertEqual(refs, ["refs/heads/etapa/12", "refs/heads/etapa/14"])
        self.assertIn("prototipo.html", str(pedidos))
        edicoes = (self.raiz / "edicoes").read_text()
        self.assertEqual(edicoes.count("--add-label agent:blocked"), 1)
        self.assertIn("issue edit 13 --add-label agent:blocked", edicoes)
        self.assertIn("segredo", edicoes)

    def test_recusa_no_publicador_nao_fecha_duplicata_nem_perde_a_seguinte(self):
        recusada = dict(number=12, tag="easy-call", comment="Fazer.")
        self.ambiente["RECUSAR"] = "12"
        (self.raiz / "pedidos").touch()
        self.lote(recusada, dict(recusada, number=13, duplicate_of=12), dict(recusada, number=14))
        edicoes = (self.raiz / "edicoes").read_text()
        self.assertIn("issue edit 12 --add-label agent:blocked", edicoes)
        self.assertIn("issue edit 13 --add-label agent:blocked", edicoes)
        self.assertIn("issue edit 14 --add-label agent:implement", edicoes)
        self.assertIn("falha na publicação", edicoes)
        self.assertIn("duplicata sem destino", edicoes)

    def test_plano_grande_chega_inteiro_por_arquivo(self):
        item = exemplo("prototype")
        material = item["material"]
        material["html"] = "<p>olá</p>\r\n" + "x" * 140000 + "\n  "
        pedidos = self.lote(item)
        (arvore,) = [dados["tree"] for rota, dados in pedidos if rota == "git/trees"]
        self.assertEqual(arvore[0]["content"].encode(), material["html"].encode())
        self.assertNotIn("PLAN:", self.partes["apply"])
