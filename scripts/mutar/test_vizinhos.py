import unittest
from unittest import mock

from scripts.mutar import aqui, relatorio, vizinhos
from scripts.mutar.apoio_de_teste_mutar import Repo

CODIGO = "def vale(a, b):\n    return a < b\n"
CASO = "import time\nimport unittest\nimport m\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        {}\n"
PROPRIO = CASO.format("self.assertFalse(m.vale(2, 2))")


def mata(pedido):
    mutante = {"arquivo": pedido.arquivo, "linha": 2, "operador": "Lt", "codigo": "<", "mutacao": "<="}
    return 1, [mutante | {"estado": "morto" if aqui.time.monotonic() < pedido.fim else "nao_rodado"}]


class Vizinhos(Repo):
    def rodar(self, prazo_s=60, motor=mata, processos=1, **testes):
        self.commitar(m="def vale(a, b):\n    return True\n", **testes)
        self.escrever("m.py", CODIGO)
        return aqui.rodar(self.raiz, "HEAD", motor, aqui.Limites(prazo_s, processos, lambda _: None))

    def test_vizinho_que_falha_fica_de_fora_com_o_nome_no_relatorio(self):
        dados = self.rodar(test_m=PROPRIO, test_ruim=CASO.format("self.fail('quebrado')"))
        self.assertEqual(dados["problemas"], [])
        self.assertEqual([m["estado"] for m in dados["mutantes"]], ["morto"])
        self.assertEqual(dados["arquivos"][0]["testes"], ["test_m.py"])
        self.assertIn("de fora (falhou sem mutante): test_ruim.py", relatorio.texto(dados))

    def test_vizinho_que_demora_fica_de_fora_e_os_outros_ficam(self):
        dados = self.rodar(
            20, test_m=PROPRIO, test_lento=CASO.format("time.sleep(60)"), test_outro=CASO.format("m.vale(1, 2)")
        )
        self.assertEqual(dados["problemas"], [])
        self.assertEqual(dados["arquivos"][0]["testes"], ["test_m.py", "test_outro.py"])
        self.assertIn("de fora (demorou sem mutante): test_lento.py", relatorio.texto(dados))
        self.assertLess(dados["segundos"], 15)

    def test_vizinho_que_derruba_o_processo_fica_de_fora(self):
        dados = self.rodar(test_m=PROPRIO, test_mata=CASO.format("import os; os._exit(3)"))
        self.assertEqual(dados["problemas"], [])
        self.assertEqual(dados["arquivos"][0]["fora"], {"test_mata.py": "falhou sem mutante"})

    def test_vizinho_que_so_falha_junto_dos_outros_sai_na_segunda_conferencia(self):
        junto = CASO.format("import sys; m.vale(1, 2); self.assertNotIn('test_z', sys.modules)")
        dados = self.rodar(test_m=PROPRIO, test_y=junto, test_z=CASO.format("m.vale(1, 2)"))
        self.assertEqual(dados["problemas"], [])
        self.assertEqual(dados["arquivos"][0]["fora"], {"test_y.py": "falhou sem mutante"})

    def test_vizinho_que_so_trava_junto_dos_outros_fica_de_fora(self):
        junto = CASO.format("import sys; m.vale(1, 2); 'test_z' in sys.modules and time.sleep(60)")
        dados = self.rodar(20, test_m=PROPRIO, test_y=junto, test_z=CASO.format("m.vale(1, 2)"))
        self.assertEqual(dados["problemas"], [])
        self.assertEqual([m["estado"] for m in dados["mutantes"]], ["morto"])
        self.assertEqual(dados["arquivos"][0]["fora"], dict.fromkeys(["test_y.py", "test_z.py"], vizinhos.DEMOROU))

    def test_vizinho_que_deixa_uma_thread_presa_fica_de_fora(self):
        presa = CASO.format("import threading; m.vale(1, 2); threading.Thread(target=time.sleep, args=(60,)).start()")
        dados = self.rodar(20, test_m=PROPRIO, test_presa=presa)
        self.assertEqual(dados["problemas"], [])
        self.assertEqual(dados["arquivos"][0]["fora"], {"test_presa.py": vizinhos.DEMOROU})

    def test_cada_vizinho_que_derruba_o_processo_gasta_a_fatia_de_todos(self):
        derruba = {f"test_x{n}": CASO.format("import os; time.sleep(1); os._exit(3)") for n in range(6)}
        dados = self.rodar(20, test_m=PROPRIO, **derruba)
        self.assertEqual(dados["problemas"], [])
        self.assertEqual(len(dados["arquivos"][0]["fora"]), 6)
        self.assertIn(vizinhos.ordem.SEM_PRAZO, dados["arquivos"][0]["fora"].values())

    def test_vizinho_que_sai_na_segunda_conferencia_nao_tira_as_copias_dos_mutantes(self):
        copias = []

        def motor(pedido):
            copias.append(len(pedido.copias))
            return mata(pedido)

        junto = CASO.format("import sys; m.vale(1, 2); self.assertNotIn('test_z', sys.modules)")
        self.rodar(motor=motor, processos=2, test_m=PROPRIO, test_y=junto, test_z=CASO.format("m.vale(1, 2)"))
        self.assertEqual(copias, [2])

    def test_teste_do_proprio_arquivo_que_falha_continua_obrigatorio(self):
        dados = self.rodar(test_m=CASO.format("self.fail('quebrado')"), test_outro=CASO.format("pass"))
        self.assertIn("os testes de m.py falham sem mutante", dados["problemas"][0])
        self.assertEqual(relatorio.codigo_de_saida(dados), 1)

    def test_teste_mudado_na_entrega_tambem_e_obrigatorio(self):
        self.commitar(m="def vale(a, b):\n    return True\n", test_m=PROPRIO, test_novo=CASO.format("pass"))
        self.escrever("m.py", CODIGO)
        self.escrever("test_novo.py", CASO.format("self.fail('quebrado')"))
        dados = aqui.rodar(self.raiz, "HEAD", self.fail, aqui.Limites(60, 1, lambda _: None))
        self.assertIn("os testes de m.py falham sem mutante", dados["problemas"][0])

    def test_sem_nenhum_teste_que_passe_nao_mede_nem_aprova(self):
        dados = self.rodar(test_ruim=CASO.format("self.fail('quebrado')"), motor=self.fail)
        self.assertIn("nenhum teste de m.py passou sem mutante: test_ruim.py", dados["problemas"])
        self.assertEqual(relatorio.codigo_de_saida(dados), 1)

    def test_prazo_estourado_nos_testes_proprios_diz_quantos_ficaram_sem_medir(self):
        with mock.patch.object(aqui, "motor", mata):
            dados = self.rodar(2, test_m=CASO.format("time.sleep(60)"))
        self.assertIn("faltaram 1 mutantes: m.py (1)", " ".join(dados["problemas"]))
        self.assertFalse(dados["arquivos"][0]["medido"])
        self.assertNotIn("APROVADO", relatorio.texto(dados).splitlines())

    def contar(self, atraso, motor):
        dados = {"problemas": []}
        rodada = aqui.Rodada(self.raiz, (self.raiz,), None, 100.0, None)
        with (
            mock.patch.object(aqui.time, "monotonic", return_value=100.0 + atraso),
            mock.patch.object(aqui, "motor", motor),
        ):
            return aqui._contar_sem_medir(rodada, "m.mjs", {2}, dados), dados["problemas"]

    def test_contagem_tem_prazo_proprio_e_avisa_quando_nao_conta(self):
        self.assertEqual(self.contar(aqui.CONTAGEM_S - 1, lambda _: (None, ["x"])), ((None, ["x"]), []))
        feito, problemas = self.contar(aqui.CONTAGEM_S, self.fail)
        self.assertIsNone(feito)
        self.assertEqual(problemas, ["não contei os mutantes de m.mjs: a contagem também passou do prazo"])
        _, problemas = self.contar(0, mock.Mock(side_effect=ImportError("sem cosmic-ray")))
        self.assertEqual(problemas, ["não contei os mutantes de m.mjs: sem cosmic-ray"])


class TriagemDeJs(unittest.TestCase):
    def test_vizinho_que_falha_demora_ou_nao_cabe_fica_de_fora(self):
        fim_ruim = aqui.processos.Feito(1, 1.0, "")
        cortado = aqui.processos.Feito(None, 8.0, "")
        respostas = {"a.test.js": (1.0, fim_ruim), "b.test.js": (8.0, cortado), "c.test.js": (20.0, None)}
        testes = ["m.test.js", *respostas, "d.test.js"]
        fora, segundos = vizinhos.triar_js(testes, ["m.test.js"], 100, lambda teste, _: respostas[teste])
        self.assertEqual(segundos, 20.0)
        self.assertEqual(
            fora,
            {"a.test.js": vizinhos.FALHOU, "b.test.js": vizinhos.DEMOROU, "d.test.js": "não coube no prazo"},
        )

    def test_so_o_vizinho_nomeado_na_falha_e_culpado(self):
        saida = "FAIL: test_a (p.test_x.T.test_a)\n"
        self.assertEqual(vizinhos.culpados(saida, ["p/test_x.py", "p/test_y.py"]), ["p/test_x.py"])
        self.assertEqual(vizinhos.culpados("nada", ["p/test_x.py", "p/test_y.py"]), ["p/test_x.py", "p/test_y.py"])


class Ensaio(unittest.TestCase):
    def fim(self, fim, segundos):
        with mock.patch.object(vizinhos.time, "monotonic", return_value=100.0):
            return vizinhos.fim_do_ensaio(fim, segundos)

    def test_limite_do_ensaio_guarda_prazo_para_os_testes_proprios(self):
        self.assertEqual(self.fim(1100.0, 1.0), 130.0)
        self.assertEqual(self.fim(1100.0, 20.0), 170.0)
        self.assertEqual(self.fim(120.0, 1.0), 110.0)
        self.assertEqual(self.fim(120.0, 8.0), 112.0)
        self.assertEqual(self.fim(120.0, 40.0), 120.0)


class Obrigatorios(unittest.TestCase):
    def test_homonimo_exato_e_mudado_sao_obrigatorios_e_vem_primeiro(self):
        testes = ["p/test_a.py", "p/test_crew.py", "p/test_crew_pasta.py", "p/test_z.py"]
        self.assertEqual(
            vizinhos.obrigatorios("p/crew.py", testes, {"p/test_z.py": {1}}), ["p/test_crew.py", "p/test_z.py"]
        )

    def test_teste_proprio_na_pasta_de_cima_tambem_e_obrigatorio(self):
        testes = ["v/test_gravar_tomada.py", "v/test_outro.py", "w/test_tomada.py"]
        self.assertEqual(vizinhos.obrigatorios("v/gravar/tomada.py", testes, {}), ["v/test_gravar_tomada.py"])
        self.assertEqual(vizinhos.obrigatorios("v/janela/roteiro.py", ["v/test_roteiro.py"], {}), ["v/test_roteiro.py"])
        self.assertEqual(vizinhos.obrigatorios("v/a/m.mjs", ["v/a/m.test.mjs"], {}), ["v/a/m.test.mjs"])

    def test_sem_homonimo_exato_valem_os_de_sufixo(self):
        testes = ["p/test_a.py", "p/test_m_bordas.py"]
        self.assertEqual(vizinhos.obrigatorios("p/m.py", testes, {}), ["p/test_m_bordas.py"])


if __name__ == "__main__":
    unittest.main()
