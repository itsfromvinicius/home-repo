import json
import os
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import Mock, patch

from scripts.fabrica import conserto, paradas, registro_do_revisor, travas, ultima_revisao
from scripts.fabrica.test_conserto import FECHO, INICIAL, OUTRO, PONTA, TESTE, achado, parecer


class Decisao(unittest.TestCase):
    def setUp(self):
        self.raiz = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.raiz / "resposta.md").write_text(FECHO, encoding="utf-8")
        self.enterContext(patch.object(conserto, "ENTREGA", self.raiz / "resposta.md"))
        self.enterContext(patch.object(conserto, "commits_do_conserto", return_value=[PONTA]))
        self.mexidos = self.enterContext(patch.object(conserto, "mexidos_no_conserto", return_value=["scripts/x.py"]))
        self.arquivos = ["scripts/x.py"]
        self.cliente = Mock()
        self.enterContext(patch.object(conserto, "Cliente", return_value=self.cliente))
        self.vigia = self.enterContext(patch.object(conserto.reserva_pr, "main"))
        self.enterContext(patch.object(conserto, "ler_pr", return_value={"head": None}))
        feito = CompletedProcess([], 1, stdout="Publicado; o GitHub roda o check\n")
        self.run = self.enterContext(patch.object(conserto.subprocess, "run", return_value=feito))
        self.ambiente = {
            "PR_NUMBER": "12",
            "HEAD_SHA": INICIAL,
            "LEFT_SHA": PONTA,
            "GITHUB_RUN_ID": "88",
            "GITHUB_OUTPUT": str(self.raiz / "saida"),
            "MEDIDOS": "{}",
        }

    def test_achado_de_seguranca_leve_fecha_como_os_outros(self):
        for conta in ("Repetição: 5 | Perigo: 3 | Nota: 15", "Repetição: 1 | Perigo: 2 | Nota: 2"):
            with self.subTest(conta):
                reservado = f"- Achado 1: segurança | {conta}"
                self.assertIn("liberado=", self.decidir(parecer(reservado)))
                (self.raiz / "saida").unlink()
        self.cliente.pedir.assert_not_called()

    def test_achado_de_seguranca_sem_fecho_para_no_chefe(self):
        for conta in ("Repetição: 5 | Perigo: 3 | Nota: 15", "Repetição: 1 | Perigo: 2 | Nota: 2"):
            with self.subTest(conta):
                self.cliente.reset_mock()
                self.assertEqual("", self.decidir(parecer(achado(), f"- Achado 2: segurança | {conta}")))
                self.assertTrue(self.comentario().startswith(travas.SEGURANCA_ABERTA.format(PONTA)))
                self.assertNotIn("Achado 2", self.comentario())

    def test_fecho_de_outro_achado_nao_cobre_a_seguranca(self):
        aberto = "- Achado 1: segurança | Repetição: 1 | Perigo: 2 | Nota: 2"
        resposta = conserto.ler_resposta(FECHO.replace("Achado 1", "Achado 2"))
        self.assertTrue(conserto.seguranca_sem_fecho(parecer(aberto, achado(2)), conserto.Conserto(resposta, (PONTA,))))

    def test_falha_com_achado_de_seguranca_nao_publica_detalhe(self):
        reservado = parecer("- Achado 1: segurança | Repetição: 1 | Perigo: 2 | Nota: 2")
        for registro_lido, aviso in ((reservado, paradas.FALHA_RESERVADA), (parecer(achado()), paradas.FALHA)):
            self.assertIs(aviso, paradas.falha_da_execucao({"head": INICIAL, "registros": [registro_lido]}))

    def test_seguranca_perigo_5_pede_a_segunda_revisao(self):
        self.assertEqual("", self.decidir(parecer("- Achado 1: segurança | Repetição: 1 | Perigo: 5 | Nota: 5")))
        self.assertIn("Perigo 5", self.comentario())
        self.assertNotIn("seguranca-sem-conserto", self.comentario())

    def test_ultimo_conserto_de_perigo_5_entra_so_com_teste_medido(self):
        antes, grave = parecer(achado(), head=OUTRO), parecer(achado(perigo=5))
        self.assertEqual("", self.decidir(antes, grave))
        self.assertIn("Perigo 5 e não traz teste", self.comentario())
        self.ambiente["MEDIDOS"] = json.dumps({"fechos": [TESTE]})
        self.assertEqual(f"liberado={PONTA}\n", self.decidir(antes, grave))

    def test_perigo_5_que_o_robo_fechou_com_teste_nao_gasta_a_segunda(self):
        self.ambiente["MEDIDOS"] = json.dumps({"fechos": [TESTE]})
        self.assertEqual(f"liberado={PONTA}\n", self.decidir(parecer(achado(perigo=5))))

    def test_conserto_serio_do_revisor_so_volta_a_ele_na_primeira(self):
        motivo = "o revisor consertou achado de Perigo 5"
        serio = parecer(achado(), extra=f"\n{ultima_revisao.PEDE_SEGUNDA}{motivo}\n")
        self.assertEqual("", self.decidir(serio))
        self.assertIn(motivo, self.comentario())
        self.run.assert_not_called()
        lidas = [f"## Standards: PASS\n\n<!-- factory:reviewed {sha} -->" for sha in (OUTRO, INICIAL)]
        self.assertEqual(f"liberado={PONTA}\n", self.decidir(serio, *lidas))

    def test_seguranca_perigo_5_sem_teste_na_segunda_para_no_chefe(self):
        reservado = parecer("- Achado 1: segurança | Repetição: 1 | Perigo: 5 | Nota: 5")
        self.assertEqual("", self.decidir(parecer(achado(), head=OUTRO), reservado))
        self.assertTrue(self.comentario().startswith(travas.SEGURANCA_ABERTA.format(PONTA)))

    def dados(self, head, registros):
        return {"head": head, "registros": registros, "arquivos": self.arquivos}

    def decidir(self, *registros, head=PONTA):
        with patch.object(conserto, "ler_pr", return_value=self.dados(head, registros)):
            conserto.decidir(self.ambiente)
        saida = self.raiz / "saida"
        return saida.read_text(encoding="utf-8") if saida.exists() else ""

    def comentario(self):
        return self.cliente.pedir.call_args.args[2]["body"]

    def test_conserto_completo_registra_e_libera_esta_ponta(self):
        self.assertEqual(f"liberado={PONTA}\n", self.decidir(parecer(achado())))
        comando = self.run.call_args.args[0]
        pares = dict(zip(comando, comando[1:]))
        self.assertEqual(PONTA, pares["--head"])
        self.assertEqual("12", pares["--pr"])
        self.assertEqual("conserto conferido (execução 88)", pares["--revisor"])
        self.assertEqual("não", pares["--exige-pessoa"])
        self.assertIn("--publicar", comando)
        self.vigia.assert_called_once_with(dict(self.ambiente, PONTA=PONTA), ["vigiar"])
        self.cliente.pedir.assert_not_called()

    def test_porta_e_alcance_do_parecer_passam_para_o_registro_do_conserto(self):
        self.decidir(parecer(achado(), extra="\nDoor: two-way\nBlast Radius: grande\n"))
        self.assertIn("--porta two-way --alcance grande", " ".join(self.run.call_args.args[0]))

    def test_prova_que_so_cabe_depois_continua_pedindo_o_dono(self):
        self.decidir(parecer(achado(), extra="\n- Só depois do merge: ver a primeira execução\n"))
        comando = self.run.call_args.args[0]
        self.assertEqual("sim", comando[comando.index("--exige-pessoa") + 1])

    def test_push_de_outra_pessoa_nao_herda_a_liberacao(self):
        for outro in (OUTRO, "0" * 40):
            self.assertEqual("", self.decidir(parecer(achado()), head=outro))
        self.run.assert_not_called()
        self.cliente.pedir.assert_not_called()

    def test_quando_nao_libera_a_pr_diz_por_que(self):
        for registros, motivo in (
            ([parecer(achado(perigo=5))], "Perigo 5"),
            ([parecer(achado(perigo=4))], "Perigo 4"),
            ([], "não há parecer único"),
        ):
            with self.subTest(motivo):
                self.assertEqual("", self.decidir(*registros))
                self.assertIn(motivo, self.comentario())
        self.run.assert_not_called()

    def test_conserto_em_trava_nao_volta_ao_revisor_e_continua_pedindo_o_sim(self):
        for nome in ("scripts/fabrica/passo.py", "AGENTS.md", "scripts/Freios/x.py", ".sandcastle/x", ".mcp.json"):
            with self.subTest(nome):
                self.mexidos.return_value = self.arquivos = [nome]
                self.assertIn("liberado=", self.decidir(parecer(achado())))
                self.assertTrue(travas.pede_sim({"arquivos": self.arquivos}))
                (self.raiz / "saida").unlink()

    def avisar(self, *nomes, resposta=FECHO, coberto=False):
        self.cliente.reset_mock()
        conserto.ENTREGA.write_text(resposta, encoding="utf-8")
        self.mexidos.return_value = list(nomes)
        with patch.object(conserto, "dispensa", return_value=coberto):
            conserto.avisar(self.ambiente)
        return self.comentario() if self.cliente.pedir.called else ""

    def test_com_o_sim_do_pedido_nem_o_que_decide_a_mescla_avisa(self):
        self.assertEqual("", self.avisar("AGENTS.md", coberto=True))
        self.assertEqual("", self.avisar("scripts/fabrica/rigor.py", coberto=True))
        self.assertIn("sim do dono", self.avisar("scripts/fabrica/rigor.py"))

    def test_conserto_em_trava_ou_instrucao_avisa_que_pede_o_sim(self):
        for nome in ("scripts/freios/x.py", ".claude/x", "docs/AGENTS.md", ".pi/x", ".mcp.json", ".sandcastle/x"):
            with self.subTest(nome):
                texto = self.avisar("scripts/x.py", nome, resposta=f"{FECHO}\n- Trava: aperta: recusa `x` <b>\n")
                marca = travas.MARCA.match(texto)
                self.assertEqual("aperta: recusa x b", marca[1])
        self.cliente.pedir.assert_called_once()
        self.assertEqual(("POST", "issues/12/comments"), self.cliente.pedir.call_args.args[:2])
        self.assertEqual("", self.avisar("scripts/x.py", "docs/x.md"))

    def test_aviso_usa_a_ultima_frase_sobre_a_trava(self):
        texto = self.avisar("AGENTS.md", resposta="- Trava: aperta: velha\n- Trava: afrouxa: nova\n")
        self.assertEqual("afrouxa: nova", travas.MARCA.match(texto)[1])

    def test_aviso_sem_frase_manda_ler_o_diff_e_frase_longa_e_cortada(self):
        self.assertIn("O que muda: o robô não disse", self.avisar("AGENTS.md"))
        longa = travas.MARCA.match(self.avisar("AGENTS.md", resposta="- Trava: afrouxa: " + "a" * 400))
        self.assertEqual(200, len(longa[1]))
        conserto.ENTREGA.unlink()
        self.mexidos.return_value = ["AGENTS.md"]
        with patch.object(conserto, "dispensa", return_value=False):
            conserto.avisar(self.ambiente)
        self.assertIn("o robô não disse", self.comentario())

    def publicar(self, aviso):
        fluxo = (Path(__file__).parents[2] / ".github/workflows/agent-implement-pr.yml").read_text(encoding="utf-8")
        passo = fluxo[fluxo.index("name: Push the fixes") :]
        passo = textwrap.dedent(passo[passo.index("run: |\n") + 7 : passo.index("\n\n      - name:")])
        falsos = 'python3() { echo "$*"; [ "$3" != avisar ] || return "$AVISO"; }\ngit() { echo "git $*"; }\n'
        ambiente = dict(os.environ, AVISO=aviso, HEAD_SHA=INICIAL, LEFT_SHA=PONTA, GH_TOKEN="x", GH_REPO="o/r")
        ambiente |= {"BRANCH": "b", "GITHUB_ENV": "/dev/null", "GITHUB_OUTPUT": "/dev/null"}
        feito = subprocess.Popen(["bash", "-ec", falsos + passo], env=ambiente, stdout=subprocess.PIPE, text=True)
        return feito.communicate()[0], feito.returncode

    def test_aviso_que_falha_impede_o_push(self):
        (certo, saiu), (falho, caiu) = self.publicar("0"), self.publicar("1")
        self.assertEqual((0, 1), (saiu, caiu))
        self.assertLess(certo.index("conserto avisar"), certo.index("push https"))
        self.assertIn("conserto avisar", falho)
        self.assertNotIn("push https", falho)

    def test_teste_medido_fecha_perigo_4(self):
        self.ambiente["MEDIDOS"] = json.dumps({"fechos": [TESTE]})
        self.assertIn("liberado=", self.decidir(parecer(achado(perigo=4))))

    def test_sem_confirmacao_do_registro_nada_e_liberado(self):
        self.run.return_value = CompletedProcess([], 1, stdout="Nada foi publicado")
        with self.assertRaises(registro_do_revisor.Recusa):
            self.decidir(parecer(achado()))
        self.assertFalse((self.raiz / "saida").exists())
