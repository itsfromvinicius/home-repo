import json
import os
import subprocess
import sys
import time
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest import mock

from scripts.mutar import aqui, ordem, relatorio
from scripts.mutar.apoio_de_teste_mutar import Repo

CODIGO = "def vale(a, b):\n    return a < b\n"
FRACO = "import unittest\nfrom m import vale\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        self.assertTrue(vale(1, 2))\n"
BOM = FRACO + "        self.assertFalse(vale(2, 2))\n"


def motor_falso(pedido):
    copia, arquivo, linhas, comando = pedido.copia, pedido.arquivo, pedido.linhas, pedido.comando
    alvo = Path(copia, arquivo)
    original = alvo.read_text(encoding="utf-8")
    alvo.write_text(original.replace("a < b", "a <= b"), encoding="utf-8")
    codigo, _, _ = aqui.sem_mutante(copia, comando)
    alvo.write_text(original, encoding="utf-8")
    estado = "morto" if codigo else "vivo"
    feito = {
        "arquivo": arquivo,
        "linha": max(linhas),
        "operador": "Lt",
        "codigo": "return a < b",
        "mutacao": "return a <= b",
    }
    return 3, [feito | {"estado": estado}]


class Rodar(Repo):
    def preparar(self, teste):
        self.commitar(m="def vale(a, b):\n    return True\n", test_m=teste)
        self.escrever("m.py", CODIGO)

    def test_teste_fraco_deixa_vivo_e_o_bom_mata(self):
        self.preparar(FRACO)
        fraco = aqui.rodar(self.raiz, "HEAD", motor_falso)
        self.assertEqual([m["estado"] for m in fraco["mutantes"]], ["vivo"])
        self.assertEqual(relatorio.codigo_de_saida(fraco), 1)
        self.escrever("test_m.py", BOM)
        bom = aqui.rodar(self.raiz, "HEAD", motor_falso)
        self.assertEqual([m["estado"] for m in bom["mutantes"]], ["morto"])
        self.assertEqual(relatorio.codigo_de_saida(bom), 0)
        self.assertEqual((bom["arquivos"][0]["no_arquivo"], bom["arquivos"][0]["nas_linhas"]), (3, 1))

    def test_filho_sem_ambiente_nao_deixa_bytecode_do_mutante_para_o_proximo_arquivo(self):
        self.preparar(BOM)
        self.escrever("n.py", "x = 1\n")
        self.escrever("test_n.py", BOM.replace("from m", "import n\nfrom m"))
        medidos = []

        def plantar(pedido):
            medidos.append(pedido.arquivo)
            if pedido.arquivo == "m.py":
                alvo = pedido.copia / "m.py"
                original = alvo.read_bytes()
                instante = alvo.stat().st_mtime_ns
                alvo.write_bytes(original.replace(b"a < b", b"a > b"))
                os.utime(alvo, ns=(instante, instante))
                subprocess.run([sys.executable, "-c", "import m"], cwd=pedido.copia, env={}, check=True)
                alvo.write_bytes(original)
                os.utime(alvo, ns=(instante, instante))
            return 0, []

        dados = aqui.rodar(self.raiz, "HEAD", plantar, aqui.Limites(processos=1))
        self.assertEqual(dados["problemas"], [])
        self.assertEqual(medidos, ["m.py", "n.py"])

    def test_sobra_na_segunda_copia_invalida_mortes_e_para_antes_do_proximo_arquivo(self):
        self.preparar(BOM)
        self.escrever("n.py", "x = 1\n")
        self.escrever("test_n.py", BOM.replace("from m", "import n\nfrom m"))
        medidos = []

        def interrompido(pedido):
            medidos.append(pedido.arquivo)
            if pedido.arquivo == "m.py":
                (pedido.copias[1] / "m.py").write_text(CODIGO.replace("<", ">"))
            return 1, [{"arquivo": pedido.arquivo, "estado": "morto", "codigo": "<", "mutacao": ">"}]

        dados = aqui.rodar(self.raiz, "HEAD", interrompido, aqui.Limites(processos=2))
        self.assertEqual(medidos, ["m.py"])
        self.assertEqual(dados["mutantes"], [])
        self.assertEqual(relatorio.codigo_de_saida(dados), 1)
        self.assertIn("copia-1", dados["problemas"][0])
        self.assertIn("m.py", dados["problemas"][0])
        self.assertEqual((self.raiz / "m.py").read_text(), CODIGO)

    def test_compara_bytes_mesmo_quando_o_indice_nao_mostra_a_mudanca(self):
        self.preparar(BOM)
        copia = self.pasta / "copia"
        aqui.copiar(self.raiz, copia)
        rodada = aqui.Rodada(self.raiz, (copia,), self.fail, 0, self.fail)
        subprocess.run(["git", "update-index", "--assume-unchanged", "m.py"], cwd=copia, check=True)
        for diferente in ("", "z"):
            with self.subTest(diferente=diferente):
                (copia / "m.py").write_text(diferente)
                with self.assertRaisesRegex(aqui.CopiaSuja, "diverge da origem: m.py"):
                    aqui._conferir_copias(rodada, "m.py")
        (copia / "m.py").write_text(CODIGO)
        (copia / "test_m.py").unlink()
        with (
            mock.patch.object(ordem, "restaurar"),
            self.assertRaisesRegex(aqui.CopiaSuja, "diverge da origem: test_m.py"),
        ):
            aqui._conferir_copias(rodada, "m.py")
        aqui._conferir_copias(rodada, "m.py")
        self.assertEqual((copia / "test_m.py").read_text(), BOM)

    def test_bytecode_que_nao_pode_ser_apagado_reprova_sem_creditar_a_morte(self):
        self.preparar(BOM)

        def falha(pedido):
            (pedido.copia.parent / "falha-restauracao").write_text("erro de permissão")
            return 1, [{"arquivo": "m.py", "estado": "morto", "codigo": "<", "mutacao": ">"}]

        dados = aqui.rodar(self.raiz, "HEAD", falha, aqui.Limites(processos=1))
        self.assertEqual(dados["mutantes"], [])
        self.assertIn("m.py: falha ao restaurar a cópia: erro de permissão", dados["problemas"][0])

    def test_interrompido_no_meio_o_worktree_fica_igual(self):
        self.preparar(BOM)
        antes = self.git("status", "--porcelain")
        copias = []

        def interrompe(pedido):
            copias.append(pedido.copia)
            Path(pedido.copia, pedido.arquivo).write_text("estragado", encoding="utf-8")
            raise KeyboardInterrupt

        self.assertRaises(KeyboardInterrupt, aqui.rodar, self.raiz, "HEAD", interrompe)
        self.assertEqual((self.raiz / "m.py").read_text(encoding="utf-8"), CODIGO)
        self.assertEqual(self.git("status", "--porcelain"), antes)
        self.assertFalse(copias[0].exists())

    def test_teste_que_ja_falha_reprova_antes_de_mutar(self):
        self.preparar(BOM.replace("assertTrue", "assertFalse"))
        dados = aqui.rodar(self.raiz, "HEAD", self.fail)
        self.assertIn("os testes de m.py falham sem mutante", dados["problemas"][0])

    def test_ferramenta_que_falha_reprova(self):
        self.preparar(BOM)

        def quebra(*_):
            raise OSError("sem cosmic-ray")

        dados = aqui.rodar(self.raiz, "HEAD", quebra)
        self.assertIn("a ferramenta falhou em m.py: sem cosmic-ray", dados["problemas"])

    def test_codigo_que_nenhum_teste_importa(self):
        self.commitar(m="x = 1\n")
        self.escrever("m.py", "x = 2\n")
        dados = aqui.rodar(self.raiz, "HEAD", self.fail)
        self.assertEqual(dados["problemas"], ["nenhum teste importa o código mudado em m.py"])

    def test_so_ocultos_reprova_e_avisa_cada_caminho(self):
        self.preparar("")
        caminhos = [".agents/test_primeiro.py", "apoio/.pasta/test_segundo.py"]
        for caminho in caminhos:
            self.escrever(caminho, BOM)
        dados = aqui.rodar(self.raiz, "HEAD", self.fail, aqui.Limites(processos=1))
        saida = relatorio.texto(dados)
        self.assertIn("REPROVADO: nenhum teste", saida)
        self.assertEqual(relatorio.codigo_de_saida(dados), 1)
        for caminho in caminhos:
            self.assertIn(f"AVISO: fora da medição (pasta oculta): {caminho}", saida)

    def test_normaliza_caminhos_sem_reordenar_os_modulos(self):
        self.preparar(BOM)
        testes = ["z.py", "a/../test_m.py", "a/.pasta/test_fora.py", ".-privada/test_x.py", "pasta/b.py"]
        with mock.patch.object(aqui.ligados, "testes_ligados", return_value={"m.py": testes}):
            dados, _ = aqui.planejar(self.raiz, "HEAD")
        self.assertEqual(dados["arquivos"][0]["testes"], ["z.py", "test_m.py", "pasta/b.py"])

    def test_so_texto_e_teste_nao_mutam(self):
        self.commitar(m="x = 1\n")
        self.escrever("LEIA.md", "oi\n")
        self.escrever("test_m.py", BOM)
        self.escrever("a.sh", "true\n")
        dados = aqui.rodar(self.raiz, "HEAD", self.fail)
        self.assertEqual((dados["arquivos"], dados["problemas"], dados["nao_conferidos"]), ([], [], ["a.sh"]))

    def test_copia_leva_o_nao_commitado_e_deixa_o_ignorado(self):
        self.commitar(m="x = 1\n")
        self.escrever(".gitignore", "segredo.txt\n")
        self.escrever("segredo.txt", "s")
        self.escrever("novo.py", "y = 1\n")
        destino = self.pasta / "copia"
        aqui.copiar(self.raiz, destino)
        self.assertTrue((destino / "novo.py").exists())
        self.assertFalse((destino / "segredo.txt").exists())

    def test_comando_por_linguagem(self):
        comando = aqui.comando_dos_testes(["a/test_x.py", "a/x.test.mjs"], python="py")
        self.assertEqual(comando, "py -B -m unittest -f a/test_x.py && node --test a/x.test.mjs")
        self.assertIn(sys.executable, aqui.comando_dos_testes(["test_x.py"]))


PELA_PORTA = (
    "import unittest\nfrom porta import vale\n\n\nclass T(unittest.TestCase):\n    def test_borda(self):\n"
    "        self.assertFalse(vale(2, 2))\n"
)
SEM_AVISOS = {"avisar": lambda _: None}


class Repeticao(Repo):
    def preparar(self, pela_porta=PELA_PORTA, **outros):
        self.commitar(
            m="def vale(a, b):\n    return True\n", porta="from m import vale\n", test_m=FRACO, test_porta=pela_porta
        )
        self.escrever("m.py", CODIGO)

    def rodar(self, motor=motor_falso, prazo_s=60):
        self.pedidos = []

        def anotando(pedido):
            self.pedidos.append(pedido)
            return motor(pedido)

        return aqui.rodar(self.raiz, "HEAD", anotando, aqui.Limites(prazo_s, 1, **SEM_AVISOS))

    def test_sobrevivente_morre_no_teste_de_quem_importa(self):
        self.preparar()
        oculto = ".agents/uma skill/test_porta.py"
        self.escrever(oculto, "from porta import vale\nraise SystemExit(3)\n")
        dados = self.rodar()
        self.assertEqual([m["estado"] for m in dados["mutantes"]], ["morto"])
        self.assertNotIn("test_porta", self.pedidos[0].comando)
        self.assertIn("test_porta.py", self.pedidos[1].comando)
        self.assertNotIn("test_m.py", self.pedidos[1].comando)
        saida = relatorio.texto(dados)
        self.assertIn(f"AVISO: fora da medição (pasta oculta): {oculto}", saida)
        self.assertIn("repetição dos 1 sobreviventes", saida)
        self.assertIn("(1 a mais): test_porta.py", saida)
        self.assertTrue(saida.endswith("APROVADO"))

    @unittest.skipUnless(find_spec("coverage"), "coverage não instalado")
    def test_repeticao_seleciona_a_mesma_linha_no_mapa_dos_indiretos(self):
        self.preparar()
        selecoes = []

        def conferir(pedido):
            mapa = ordem.ler_mapa(os.environ[ordem.PASTA], pedido.arquivo)
            selecoes.append(ordem.selecionar(mapa, pedido.copia / pedido.arquivo, pedido.linhas))
            return motor_falso(pedido)

        dados = self.rodar(conferir)
        self.assertEqual(selecoes, [{"test_m.T.test_a"}, {"test_porta.T.test_borda"}])
        self.assertEqual([m["estado"] for m in dados["mutantes"]], ["morto"])

    def test_prazo_termina_na_coleta_sem_iniciar_medicao_nem_motor(self):
        self.preparar()
        with mock.patch.object(aqui, "time", wraps=time) as relogio, mock.patch.object(aqui, "sem_mutantes") as medir:
            relogio.monotonic.return_value = 0

            def esgotar(*args):
                relogio.monotonic.return_value = 60
                return 60, None

            medir.side_effect = esgotar
            dados = self.rodar()
        medir.assert_called_once()
        self.assertEqual(self.pedidos, [])
        self.assertIn("PARCIAL", dados["problemas"][0])

    def test_sem_sobrevivente_ou_com_motivo_aceito_nao_repete(self):
        self.preparar()
        entrada = {"arquivo": "m.py", "codigo": "return a < b", "mutacao": "return a <= b", "motivo": "dá igual"}
        self.escrever(aqui.EQUIVALENTES, json.dumps([entrada]))
        dados = self.rodar()
        self.assertEqual([m["estado"] for m in dados["mutantes"]], ["aceito"])
        self.assertEqual(len(self.pedidos), 1)

    def test_em_duas_maquinas_o_equivalente_so_e_aceito_depois_da_repeticao(self):
        self.preparar()
        entrada = {"arquivo": "m.py", "codigo": "return a < b", "mutacao": "return a <= b", "motivo": "dá igual"}
        self.escrever(aqui.EQUIVALENTES, json.dumps([entrada]))
        limites = aqui.Limites(processos=1, fatia=(0, 2), **SEM_AVISOS)
        dados = aqui.rodar(self.raiz, "HEAD", motor_falso, limites)
        self.assertEqual([m["estado"] for m in dados["mutantes"]], ["morto"])

    def test_teste_maior_que_falha_sem_mutante_nao_mata_ninguem(self):
        self.preparar(PELA_PORTA.replace("assertFalse", "assertTrue"))
        dados = self.rodar()
        self.assertEqual([m["estado"] for m in dados["mutantes"]], ["vivo"])
        self.assertEqual(len(self.pedidos), 1)
        self.assertEqual(dados["problemas"], [])
        self.assertEqual(dados["arquivos"][0]["fora"], {"test_porta.py": "falhou sem mutante"})
        self.assertEqual(dados["arquivos"][0]["repeticao"]["testes"], [])

    def test_prazo_na_repeticao_sai_parcial_e_diz_os_testes_de_fora(self):
        self.preparar()

        def demora_na_repeticao(pedido):
            if len(self.pedidos) == 1:
                return motor_falso(pedido)
            time.sleep(max(0, pedido.fim - time.monotonic()))
            return 0, []

        dados = self.rodar(demora_na_repeticao, prazo_s=5)
        self.assertEqual([m["estado"] for m in dados["mutantes"]], ["vivo"])
        self.assertEqual(
            dados["problemas"],
            ["PARCIAL: prazo interno estourado, 1 sobreviventes de m.py ficaram sem estes testes: test_porta.py"],
        )

    def test_parcial_conta_so_o_sobrevivente_sem_resposta(self):
        self.preparar()
        base = {"arquivo": "m.py", "linha": 2, "operador": "op", "codigo": "c", "mutacao": "d"}
        primeiro = base | {"id": ["op", 0], "estado": "vivo"}
        segundo = base | {"id": ["op", 1], "estado": "vivo"}

        def resposta_parcial(pedido):
            if pedido.so is None:
                return 2, [primeiro, segundo]
            relogio.monotonic.return_value = pedido.fim
            return 2, [primeiro | {"estado": "morto"}]

        with mock.patch.object(aqui, "time", wraps=time) as relogio:
            dados = self.rodar(resposta_parcial)
        self.assertEqual([(m["id"][1], m["estado"]) for m in dados["mutantes"]], [(0, "morto"), (1, "vivo")])
        self.assertEqual(
            dados["problemas"],
            ["PARCIAL: prazo interno estourado, 1 sobreviventes de m.py ficaram sem estes testes: test_porta.py"],
        )

    def test_prazo_gasto_na_primeira_rodada_nem_comeca_a_repeticao(self):
        self.preparar()

        def gasta_tudo(pedido):
            feito = motor_falso(pedido)
            time.sleep(max(0, pedido.fim - time.monotonic()))
            return feito

        dados = self.rodar(gasta_tudo, prazo_s=5)
        self.assertEqual(len(self.pedidos), 1)
        self.assertIn("sem estes testes: test_porta.py", dados["problemas"][0])

    def test_cada_arquivo_repete_so_os_seus_e_o_js_usa_teste_em_js(self):
        um = "def vale():\n    return 1\n"
        importa = "import { x } from './j.mjs'\n"
        caso = "import unittest\nimport {}\n\n\nclass T(unittest.TestCase):\n    def test_a(self):\n        pass\n"
        self.commitar(a=um, m=um, test_a=caso.format("a"), test_m=caso.format("m"), pa="import a\n", pm="import m\n")
        self.commitar(test_pa=caso.format("pa"), test_pm=caso.format("pm"))
        self.escrever("j.mjs", "export const x = 1\n")
        self.escrever("j.test.mjs", importa)
        self.escrever("k.mjs", importa)
        self.escrever("k.test.mjs", "import './k.mjs'\n")
        self.git("add", "-A")
        self.commitar()
        for caminho in ("a.py", "m.py"):
            self.escrever(caminho, um.replace("1", "2"))
        self.escrever("j.mjs", "export const x = 2\n")
        pedidos = []

        def tudo_vivo(pedido):
            pedidos.append(pedido)
            base = {"arquivo": pedido.arquivo, "linha": 1, "operador": "op", "codigo": "c", "mutacao": "d"}
            return 1, [base | {"estado": "vivo"}]

        dados = aqui.rodar(self.raiz, "HEAD", tudo_vivo, aqui.Limites(processos=2, **SEM_AVISOS))
        repetidos = {i["arquivo"]: i["repeticao"] for i in dados["arquivos"]}
        esperado = {"a.py": "test_pa.py", "j.mjs": "k.test.mjs", "m.py": "test_pm.py"}
        self.assertEqual(repetidos, {a: {"sobreviventes": 1, "testes": [t]} for a, t in esperado.items()})
        self.assertEqual({len(p.copias) for p in pedidos if p.arquivo == "j.mjs"}, {1})
        self.assertEqual(dados["problemas"], [])

    def test_so_o_sobrevivente_e_pedido_e_marcado(self):
        self.preparar()
        base = {"arquivo": "m.py", "linha": 2, "ate": 3, "operador": "op", "codigo": "c", "mutacao": "d"}

        def dois_na_mesma_linha(pedido):
            if pedido.so is None:
                return 2, [base | {"id": ["op", 0], "estado": "morto"}, base | {"id": ["op", 1], "estado": "vivo"}]
            return 2, [base | {"id": ["op", 1], "estado": "morto", "por_tempo": True}]

        dados = self.rodar(dois_na_mesma_linha)
        self.assertEqual((self.pedidos[1].so, self.pedidos[1].linhas), (frozenset({("op", 1)}), {2, 3}))
        self.assertEqual([m["estado"] for m in dados["mutantes"]], ["morto", "morto"])
        self.assertEqual([m.get("por_tempo", False) for m in dados["mutantes"]], [False, True])
        self.assertEqual(dados["arquivos"][0]["nas_linhas"], 2)


if __name__ == "__main__":
    unittest.main()
