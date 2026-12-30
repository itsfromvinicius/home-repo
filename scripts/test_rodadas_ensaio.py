import datetime
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

from scripts.ensaio_estado import MARCA

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ISSUE = 901
FORA = ("gh", "lavish-axi", "ssh", "herdr")
TIPOS = dict(q1="grilling", q2="prototype", q3="benchmark", q4="task")


def slide(titulo, opcoes=("Sim", "Não")):
    return dict(
        pergunta=titulo,
        opcoes=[dict(nome=nome) for nome in opcoes],
        recomendada=opcoes[0],
        motivo="é fictício",
        se_errar="Volta fácil.",
        visual=dict(tipo="numeros", legenda="exemplo", itens=[dict(valor="1", nome="hoje")]),
    )


def pergunta(nome, versao=1):
    opcoes = ("A", "B", "C") if TIPOS[nome] == "prototype" else ("Sim", "Não")
    return dict(pergunta=nome, versao=versao, tipo=TIPOS[nome], slide=slide("Pergunta %s?" % nome, opcoes))


def rodada(*perguntas):
    return dict(acao="abrir", issue=ISSUE, perguntas=list(perguntas) or [pergunta(nome) for nome in TIPOS])


def voto(nome, envio, opcao="Sim", versao=1):
    return dict(acao="votar", issue=ISSUE, pergunta=nome, versao=versao, envio=envio, opcao=opcao)


def pulo(nome, envio, versao=1):
    return dict(acao="pular", issue=ISSUE, pergunta=nome, versao=versao, envio=envio)


class Ensaio(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.pasta)
        self.estado = os.path.join(self.pasta, "ensaio")
        self.de_verdade = os.path.join(self.pasta, "de-verdade")
        self.chamadas = os.path.join(self.pasta, "chamadas.txt")
        self.saidas = []
        falsos = os.path.join(self.pasta, "bin")
        os.mkdir(falsos)
        for nome in FORA:
            caminho = os.path.join(falsos, nome)
            with open(caminho, "w", encoding="utf-8") as f:
                f.write('#!/bin/sh\necho %s >> "%s"\nexit 1\n' % (nome, self.chamadas))
            os.chmod(caminho, 0o755)
        self.ambiente = dict(os.environ, PATH=falsos + os.pathsep + os.environ["PATH"])
        self.ambiente.update(CREW_STATE_DIR=self.de_verdade, TIME_STATE_DIR=self.de_verdade)

    def rodar(self, evento, pasta=None):
        caminho = os.path.join(self.pasta, "evento.json")
        with open(caminho, "w", encoding="utf-8") as f:
            json.dump(evento, f)
        comando = [sys.executable, "-m", "scripts.rodadas_ensaio", "--pasta", pasta or self.estado, caminho]
        saida = subprocess.run(comando, cwd=RAIZ, env=self.ambiente, capture_output=True, text=True, timeout=60)
        self.saidas.append(saida.stdout + saida.stderr)
        return saida

    def recibo(self, evento, codigo=0):
        saida = self.rodar(evento)
        self.assertEqual(saida.returncode, codigo, saida.stderr)
        return json.loads(saida.stdout)

    def recusa(self, motivo, evento):
        antes = self.gravado()
        recibo = self.recibo(evento, codigo=1)
        self.assertEqual(recibo["resultado"], "recusado")
        self.assertIn(motivo, recibo["motivo"])
        self.assertEqual(self.gravado(), antes)

    def gravado(self):
        caminho = os.path.join(self.estado, "decisions.jsonl")
        if not os.path.exists(caminho):
            return []
        with open(caminho, encoding="utf-8") as f:
            return [json.loads(linha) for linha in f]

    def pagina(self, issue=ISSUE):
        with open(os.path.join(self.estado, "superficie-privada.json"), encoding="utf-8") as f:
            return json.load(f)[str(issue)]

    def decisoes(self):
        juntas = {}
        for linha in self.gravado():
            juntas.setdefault(linha["id"].split("/")[1], {}).update(linha)
        return juntas


class DuasRodadas(Ensaio):
    def test_uma_de_quatro_e_depois_as_tres_em_processos_separados(self):
        self.assertEqual(self.recibo(rodada())["proxima"], "q1")

        um = self.recibo(voto("q1", "e1"))
        self.assertEqual((um["resultado"], um["proxima"], um["versao"], um["envio"]), ("salvo", "q2", 1, "e1"))
        self.assertEqual(len(um["recibo"]), 10)
        self.assertEqual([d["status"] for d in self.decisoes().values()], ["answered", "open", "open", "open"])

        self.assertEqual(self.recibo(rodada())["perguntas"], 0)
        pulado = self.recibo(pulo("q2", "e2"))
        self.assertEqual((pulado["resultado"], pulado["proxima"]), ("pulado", "q3"))
        self.assertEqual(self.decisoes()["q2"]["status"], "open")
        self.recusa("envio repetido", pulo("q2", "e2"))
        self.recusa("envio repetido", voto("q1", "e1"))
        self.recusa("já foi respondida", voto("q1", "e3"))

        self.assertEqual(self.recibo(rodada(pergunta("q3", versao=2)))["perguntas"], 1)
        self.recusa("voto vencido", voto("q3", "e4", versao=1))
        self.assertEqual(self.recibo(voto("q3", "e5", versao=2))["proxima"], "q4")
        self.assertEqual(self.recibo(voto("q4", "e6"))["proxima"], "q2")
        fim = self.recibo(voto("q2", "e7", opcao="C"))
        self.assertIsNone(fim["proxima"])
        guardadas = self.decisoes()
        self.assertEqual((guardadas["q2"]["answer"], guardadas["q2"]["id"]), ("C", "901/q2"))
        self.assertEqual(guardadas["q3"]["versao_da_intencao"], 2)

    def test_o_voto_nao_sai_do_ensaio(self):
        self.recibo(rodada())
        for numero, nome in enumerate(TIPOS):
            self.recibo(voto(nome, "e%d" % numero, opcao="A" if nome == "q2" else "Sim"))

        self.assertFalse(os.path.exists(self.chamadas), "o ensaio chamou uma ferramenta de fora")
        self.assertFalse(os.path.exists(self.de_verdade), "o ensaio mexeu no estado de verdade")
        self.assertFalse(os.path.exists(os.path.join(self.estado, "events.jsonl")))
        self.assertEqual({d["entrega"] for d in self.decisoes().values()}, {"pendente"})

    def test_o_link_fica_so_no_arquivo_privado(self):
        self.recibo(rodada())
        caminho = os.path.join(self.estado, "superficie-privada.json")
        pagina = self.pagina()
        self.recibo(voto("q1", "e1"))

        self.assertEqual([c["id"] for c in pagina["cartoes"]], ["901/q1", "901/q2", "901/q3", "901/q4"])
        self.assertEqual(stat.S_IMODE(os.stat(caminho).st_mode), 0o600)
        chave = pagina["link"].rsplit("/", 1)[1]
        for saida in self.saidas:
            self.assertNotIn(chave, saida)
            self.assertNotIn("/session/", saida)

    def test_a_pagina_privada_mostra_so_o_que_falta_no_mesmo_link(self):
        self.recibo(rodada())
        link = self.pagina()["link"]

        self.recibo(voto("q1", "e1"))
        self.assertEqual([c["id"] for c in self.pagina()["cartoes"]], ["901/q2", "901/q3", "901/q4"])

        self.recibo(rodada())
        self.recibo(pulo("q2", "e2"))
        self.assertEqual([c["id"] for c in self.pagina()["cartoes"]], ["901/q3", "901/q4", "901/q2"])
        self.assertEqual(self.pagina()["link"], link)

    def test_cada_issue_tem_a_propria_pagina(self):
        self.recibo(rodada())
        self.recibo(dict(rodada(pergunta("q1")), issue=902))
        outra = self.pagina(902)

        self.recibo(voto("q1", "e1"))

        self.assertEqual([c["id"] for c in self.pagina()["cartoes"]], ["901/q2", "901/q3", "901/q4"])
        self.assertEqual([c["id"] for c in outra["cartoes"]], ["902/q1"])
        self.assertEqual(self.pagina(902), outra)
        self.assertNotEqual(self.pagina()["link"], outra["link"])

    def test_issue_em_texto_e_a_mesma_issue(self):
        self.recibo(rodada())
        self.recibo(dict(rodada(pergunta("q1")), issue=90))

        self.assertEqual(self.recibo(dict(voto("q1", "e1"), issue=str(ISSUE)))["proxima"], "q2")

        self.assertEqual([c["id"] for c in self.pagina()["cartoes"]], ["901/q2", "901/q3", "901/q4"])
        self.assertEqual([c["id"] for c in self.pagina(90)["cartoes"]], ["90/q1"])

    def test_a_pagina_e_trocada_inteira_e_nunca_reescrita_no_lugar(self):
        self.recibo(rodada())
        antes = self.pagina()

        with open(os.path.join(self.estado, "superficie-privada.json"), encoding="utf-8") as aberta:
            self.recibo(voto("q1", "e1"))
            self.assertEqual(json.load(aberta)[str(ISSUE)], antes)

        self.assertNotEqual(self.pagina(), antes)

    def test_o_recibo_diz_o_que_foi_simulado_e_o_que_nao_rodou(self):
        recibo = self.recibo(rodada())

        self.assertIn("Lavish", recibo["simulado"])
        self.assertIn("lógica da página de Decisões", recibo["executado"])
        self.assertIn("Lavish real", recibo["nao_executado"])


class Recusas(Ensaio):
    def test_evento_ruim_nao_grava_nada(self):
        self.recibo(rodada())

        self.recusa("sem id de envio", voto("q1", ""))
        self.recusa("não existe", voto("q9", "e1"))
        self.recusa("essa opção não existe", voto("q1", "e1", opcao="Talvez"))
        self.recusa("ação desconhecida", dict(voto("q1", "e1"), acao="fechar"))
        self.recusa("tipo desconhecido", rodada(dict(pergunta("q1", versao=2), tipo="implement")))
        self.recusa("2 ou 3 opções", rodada(dict(pergunta("q1", versao=2), slide=slide("Só uma?", ("Sim",)))))

    def test_evento_sem_issue_e_recusado_sem_gravar_nada(self):
        pagina = os.path.join(self.estado, "superficie-privada.json")
        eventos = [rodada(), dict(rodada(), perguntas=[]), voto("q1", "e1"), pulo("q1", "e2")]
        for evento in eventos:
            ausente = {campo: valor for campo, valor in evento.items() if campo != "issue"}
            for sem in (ausente, dict(evento, issue=None), dict(evento, issue="")):
                with self.subTest(evento=sem):
                    self.recusa("veio sem issue", sem)
                    self.assertFalse(os.path.exists(pagina))

    def test_versao_antiga_da_rodada_nao_volta_a_pergunta(self):
        self.recibo(rodada(pergunta("q1", versao=2)))

        self.assertEqual(self.recibo(rodada(pergunta("q1", versao=1)))["perguntas"], 0)
        self.assertEqual(self.decisoes()["q1"]["versao_da_intencao"], 2)

    def test_versao_nova_nao_carrega_o_pulo_da_anterior(self):
        self.recibo(rodada(pergunta("q1"), pergunta("q2")))
        self.recibo(pulo("q1", "e1"))
        self.assertEqual(self.recibo(pulo("q2", "e2"))["proxima"], "q1")

        self.assertEqual(self.recibo(rodada(pergunta("q2", versao=2)))["proxima"], "q2")

    def test_versao_nova_nao_carrega_a_aprovacao_da_anterior(self):
        gasto = pergunta("q1")
        gasto["slide"].update(tipo="gasto", efeito="Gasta R$ 1", trava="o resto")
        gasto["slide"]["opcoes"] = [dict(nome="Sim", aprova=True), dict(nome="Não", nada=True)]
        self.recibo(rodada(gasto))
        self.recusa("falta confirmar", voto("q1", "e1"))

        self.recibo(rodada(pergunta("q1", versao=2)))

        self.assertIsNone(self.decisoes()["q1"]["trava"])
        self.assertEqual(self.recibo(voto("q1", "e2", versao=2))["resposta"], "Sim")

    def test_a_pergunta_espera_mais_de_sete_dias(self):
        self.recibo(rodada())
        antes = (datetime.datetime.now().astimezone() - datetime.timedelta(days=8)).isoformat()
        with open(os.path.join(self.estado, "decisions.jsonl"), "a", encoding="utf-8") as f:
            f.writelines(json.dumps(dict(id="901/" + nome, at=antes)) + "\n" for nome in TIPOS)

        self.assertEqual(self.recibo(rodada())["proxima"], "q1")
        self.assertEqual(self.recibo(voto("q1", "e1"))["proxima"], "q2")

    def test_prazo_ruim_e_recusado_antes_de_gravar(self):
        com_prazo = pergunta("q1")
        com_prazo["slide"]["prazo"] = "amanhã"
        self.recusa("prazo precisa ser", rodada(com_prazo))

        com_prazo["slide"]["prazo"] = "2027-01-02T10:00"
        self.assertEqual(self.recibo(rodada(com_prazo))["proxima"], "q1")

    def test_a_proxima_pergunta_e_sempre_da_mesma_issue(self):
        self.recibo(rodada(pergunta("q1")))
        self.recibo(dict(rodada(pergunta("q2")), issue=902))

        self.assertIsNone(self.recibo(voto("q1", "e1"))["proxima"])

    def test_pasta_com_estado_alheio_e_recusada(self):
        alheia = os.path.join(self.pasta, "alheia")
        os.mkdir(alheia)
        with open(os.path.join(alheia, "decisions.jsonl"), "w", encoding="utf-8"):
            pass

        saida = self.rodar(rodada(), pasta=alheia)

        self.assertNotEqual(saida.returncode, 0)
        self.assertIn("não são do ensaio", saida.stderr)
        self.assertNotIn(MARCA, os.listdir(alheia))


class NomesETipos(Ensaio):
    def skill(self, *partes):
        with open(os.path.join(RAIZ, ".agents", "skills", *partes), encoding="utf-8") as f:
            return f.read()

    def test_as_skills_e_os_tipos_existem_como_o_ensaio_usa(self):
        for nome in ("wayfinder", "research", "prototype", "grilling"):
            self.assertIn("\nname: %s\n" % nome, self.skill(nome, "SKILL.md"))
        self.assertIn("one of `research`, `prototype`, `grilling`, `task`", self.skill("wayfinder", "SKILL.md"))
        self.assertIn("Default to **3 variants**", self.skill("prototype", "UI.md"))

    def test_benchmark_e_pesquisa_experimental_sem_vencedor(self):
        self.recibo(rodada())

        q3 = self.decisoes()["q3"]
        self.assertEqual((q3["tipo_wayfinder"], q3["modalidade"], q3["experimental"]), ("research", "benchmark", True))
        self.assertNotIn("vencedor", q3)
        self.assertFalse(self.decisoes()["q1"]["experimental"])


if __name__ == "__main__":
    unittest.main()
