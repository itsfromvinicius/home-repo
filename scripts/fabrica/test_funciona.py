import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.fabrica import funciona

USO = {"answer": "sim", "used": "python3 -m scripts.fabrica.passo", "result": "parou a PR", "where": "no parecer"}
IMPORTA = "from scripts.fabrica import {}\nfrom scripts.fabrica.simulador import Simulador\n"


class Funciona(unittest.TestCase):
    def setUp(self):
        self.raiz = Path(self.enterContext(tempfile.TemporaryDirectory()))
        pasta = self.raiz / "scripts/fabrica"
        pasta.mkdir(parents=True)
        (pasta / "test_passo.py").write_text(IMPORTA.format("passo"), encoding="utf-8")
        (pasta / "test_solto.py").write_text("from scripts.fabrica import sino\n", encoding="utf-8")

    def falta(self, arquivos=("scripts/x.py",), depois=(), **resposta):
        parecer = {"works": USO | resposta, "proofAfterMerge": list(depois)}
        return funciona.incompleta(parecer, list(arquivos), self.raiz)

    def test_uso_de_verdade_passa(self):
        self.assertIsNone(self.falta())
        self.assertIsNone(self.falta(answer="não"))
        self.assertIsNone(self.falta(used="python3 -m unittest scripts.t && python3 scripts/x.py"))

    def test_campo_vazio_e_recusado(self):
        for campo in ("used", "result", "where"):
            self.assertIn("falta dizer", self.falta(**{campo: "  "}))

    def test_teste_de_unidade_sozinho_nao_responde(self):
        for comando in (
            "python3 -m unittest scripts.fabrica.test_solto",
            "python -m pytest x; npx vitest run",
            "CI=1 npm test",
            "`node --test a.ts`",
            "Rodei `python3 -m unittest scripts.fabrica.test_solto` e passou",
            "cd /tmp && timeout 60 python3 -P -m unittest scripts.fabrica.test_solto | tail -3",
            "python3.12 -m unittest x; .venv/bin/pytest x; pnpm test",
        ):
            self.assertIn("sozinho não responde", self.falta(used=comando), comando)

    def test_uso_real_contado_junto_do_teste_responde(self):
        teste = "python3 -m unittest scripts.fabrica.test_solto"
        for uso in ("abri a página no navegador", "python3 scripts/x.py", "./x.sh", "ensaiei com o Simulador"):
            self.assertIsNone(self.falta(used=f"{teste} e {uso}"), uso)
        self.assertIsNone(self.falta(used="abri a página e cliquei em Enviar"))

    def test_mudanca_so_de_teste_e_usada_rodando_o_teste(self):
        roda = {"used": "python3 -m unittest scripts.fabrica.test_solto"}
        teste = "scripts/fabrica/test_solto.py"
        self.assertIsNone(self.falta([teste, "a/b.test.ts", "docs/a.md"], **roda))
        for nome in ("scripts/x.py", "AGENTS.md", "scripts/testa.py"):
            self.assertIn("sozinho não responde", self.falta([teste, nome], **roda), nome)
        self.assertIn("sozinho não responde", self.falta(["docs/a.md"], **roda))

    def test_ensaio_com_o_simulador_responde(self):
        self.assertIsNone(self.falta(used="python3 -m unittest scripts.fabrica.test_passo.Classe.test_caso"))

    def test_print_citado_tem_de_existir(self):
        self.assertIn("não existe", self.falta(where="/tmp/evidence/nao-existe-1661.png"))
        with mock.patch.object(Path, "is_file", return_value=True):
            self.assertIsNone(self.falta(where="/tmp/evidence/tela.png"))

    def test_nao_deu_para_ver_pede_motivo_e_o_que_sobrou(self):
        caso = {"answer": "não deu para ver", "unseen": "scripts/x.py", "reason": "só o GitHub real dispara"}
        self.assertIsNone(self.falta(depois=["ver a execução"], **caso))
        self.assertIn("sem o motivo", self.falta(depois=["x"], **caso | {"reason": " "}))
        self.assertIn("proofAfterMerge", self.falta(**caso))
        self.assertIn("unseen", self.falta(depois=["x"], **caso | {"unseen": "outro.py"}))

    def test_sim_com_prova_para_depois_tambem_pede_o_motivo(self):
        motivo = {"reason": "só o GitHub real dispara", "unseen": "scripts/x.py"}
        self.assertIn("sem o motivo", self.falta(depois=["x"]) or "")
        self.assertIsNone(self.falta(depois=["x"], **motivo))
        self.assertIsNone(self.falta(depois=["x"], answer="não"))
        self.assertIn("Por que só depois", funciona.secao({"works": USO | motivo, "proofAfterMerge": ["x"]}))
        coberto = "scripts/fabrica/passo.py"
        self.assertIn("o ensaio cobre", self.falta([coberto], ["x"], **motivo | {"unseen": coberto}) or "")
        arquivos = ["docs/a.md", "scripts/x.py"]
        self.assertIn("unseen", self.falta(arquivos, ["x"], **motivo | {"unseen": "docs/a.md"}) or "")

    def test_so_texto_nao_ganha_espera(self):
        self.assertIn("não ganha espera", self.falta(["docs/a.md"], ["ver na main"], answer="só texto") or "")

    def test_o_que_o_ensaio_cobre_nao_fica_sem_ver(self):
        caso = {"answer": "não deu para ver", "reason": "só depois", "depois": ["x"]}
        coberto, fora = "scripts/fabrica/passo.py", "scripts/fabrica/sino.py"
        self.assertIn("o ensaio cobre", self.falta([coberto], unseen=coberto, **caso))
        self.assertIsNone(self.falta([fora], unseen=fora, **caso))

    def test_so_texto_nao_vale_para_instrucao_nem_codigo(self):
        self.assertIsNone(self.falta(["docs/a.md"], answer="só texto"))
        for nome in ("scripts/x.py", ".sandcastle/agent-workflows/review/prompt.md", "AGENTS.md"):
            self.assertIn("efeito em execução", self.falta(["docs/a.md", nome], answer="só texto"), nome)

    def test_parada_so_quando_nao_funciona_ou_ficou_sem_resposta(self):
        self.assertIsNone(funciona.motivo_da_parada(USO))
        self.assertIsNone(funciona.motivo_da_parada(USO | {"answer": "não deu para ver"}))
        self.assertIn("não funciona", funciona.motivo_da_parada(USO | {"answer": "não"}))
        self.assertIn("falta x", funciona.motivo_da_parada(USO | {"incomplete": "falta x"}))

    def test_secao_em_linguagem_simples_sem_dado_reservado(self):
        token = "ghp_" + "a1B2" * 9
        parecer = {"works": USO | {"where": "/tmp/evidence/a.png", "result": f"<!-- x {token}"}}
        texto = funciona.secao(parecer | {"proofAfterMerge": ["ver o sino"]})
        self.assertIn("**Funciona: sim.** [omitido]", texto)
        self.assertIn("- Onde ver: print a.png, no comentário da revisão", texto)
        self.assertIn("- Primeiro caso real: ver o sino", texto)
        self.assertNotIn("Por que só depois", funciona.secao({"works": USO | {"reason": "limite"}}))
        depois = funciona.secao({"works": USO | {"answer": "não deu para ver", "reason": "só na main"}})
        self.assertIn("- Por que só depois: só na main", depois)
        sem = funciona.secao({"works": USO | {"incomplete": "x"}})
        self.assertIn("**Funciona: não respondido.**", sem)

    def test_secao_nao_fecha_issue(self):
        texto = funciona.secao({"works": USO | {"result": "fixes #12"}})
        self.assertIn("Referência: #12", texto)

    def test_secao_fica_no_alto_depois_do_cartao_e_e_trocada(self):
        cartao = "## Para decidir\n- **Muda:** x\n\n## Summary\ns"
        primeiro = funciona.no_alto(cartao, "## Funciona\n\num")
        self.assertEqual("## Para decidir\n- **Muda:** x\n\n## Funciona\n\num\n\n## Summary\ns\n", primeiro)
        trocado = funciona.no_alto(primeiro.replace("\n", "\r\n"), "## Funciona\n\ndois")
        self.assertEqual(primeiro.replace("\num\n", "\ndois\n"), trocado)
        self.assertEqual("## Funciona\n\num\n\ntexto\n", funciona.no_alto("texto", "## Funciona\n\num"))
        self.assertEqual("## Para decidir\nx\n\n## Funciona\n", funciona.no_alto("## Para decidir\nx", "## Funciona"))

    def test_trocar_a_secao_nao_apaga_o_texto_de_baixo(self):
        secao = "## Funciona\n\n**Funciona: sim.** {}\n- Usado: x"
        primeiro = funciona.no_alto("texto do autor\n\n- item", secao.format("um"))
        trocado = funciona.no_alto(primeiro, secao.format("dois"))
        self.assertEqual(f"{secao.format('dois')}\n\ntexto do autor\n\n- item\n", trocado)

    def test_main_le_a_diferenca_e_devolve_falta_e_secao(self):
        entrada = io.StringIO(json.dumps({"works": USO | {"answer": "só texto"}}))
        with (
            mock.patch.object(funciona, "git", return_value="scripts/x.py\0") as git,
            mock.patch.object(sys, "stdin", entrada),
            contextlib.redirect_stdout(io.StringIO()) as saida,
        ):
            funciona.main("main")
        self.assertEqual("refs/remotes/origin/main...HEAD", git.call_args.args[-1])
        dito = json.loads(saida.getvalue())
        self.assertIn("efeito em execução", dito["incomplete"])
        self.assertIn("**Funciona: não respondido.**", dito["section"])


if __name__ == "__main__":
    unittest.main()
