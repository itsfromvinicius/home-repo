import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from textwrap import dedent

from scripts.fabrica import etapa
from scripts.fabrica.test_etapa import BASE, REPO, exemplo
from scripts.fabrica.test_fluxos_dos_agentes import jobs

CLIENTE = """
import json, sys
from pathlib import Path
raiz = Path(__file__).parent
if sys.argv[2] == 'view':
    print('agent:in-progress')
    sys.exit()
if sys.argv[1] != 'api':
    with (raiz/'edicoes').open('a') as f:
        print(*sys.argv[1:], file=f)
    sys.exit()
rota = sys.argv[2].split('/', 3)[3]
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
        shell = dedent(bloco).replace("/tmp/", str(self.raiz) + "/")
        return subprocess.run(["bash", "-e", "-c", shell], env=self.ambiente, capture_output=True, text=True)

    def lote(self, *itens):
        self.plano.write_text(json.dumps({"issues": itens}, ensure_ascii=False))
        self.ambiente["BATCH"] = json.dumps([i["number"] for i in itens])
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

    def test_repetida_nao_impede_a_seguinte(self):
        item = exemplo(kind="technical", change="Rever o guia.")
        self.lote(item)
        pedidos = self.lote(item, dict(exemplo(), number=14))
        rotas = [rota for rota, _ in pedidos]
        self.assertEqual(rotas.count("issues"), 1)
        self.assertEqual(rotas.count("issues/12/comments"), 1)
        self.assertEqual(rotas.count("issues/14/comments"), 1)
        self.assertEqual(rotas.count("git/refs"), 2)
        self.assertIn("issue edit 12 --add-label agent:blocked", (self.raiz / "edicoes").read_text())
        self.assertIn("issue edit 14 --remove-label agent:in-progress", (self.raiz / "edicoes").read_text())

    def test_plano_grande_chega_inteiro_por_arquivo(self):
        item = exemplo("prototype")
        material = item["material"]
        material["data"] = "  á\r\n" + "x" * 140000 + "\n  "
        material["html"] = "<p>olá</p>\r\n"
        pedidos = self.lote(item)
        (arvore,) = [dados["tree"] for rota, dados in pedidos if rota == "git/trees"]
        self.assertIn(material["data"].encode(), arvore[0]["content"].encode())
        self.assertEqual(arvore[1]["content"].encode(), material["html"].encode())
        self.assertNotIn("PLAN:", self.partes["apply"])
