import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import texto_ao_modelo
from scripts.ensaio_de_agente import __main__, agente, caso, ensaio

RAIZ = Path(__file__).resolve().parents[2]
SELECAO = ".sandcastle/agent-workflows/explore/prompt.md"
CASO = {
    "nome": "pedido claro",
    "alvo": ["prompt.md"],
    "modelo": "claude-sonnet-5-6",
    "variaveis": {"NUMBER": "7"},
    "entrada": "pedido sintético",
    "formato": "Responda em JSON.",
    "confere": {"campos": {"tag": ["easy-call"]}},
}


def resposta(tag="easy-call", custo=0.01, tokens=100):
    return agente.Resposta(json.dumps({"tag": tag}), custo, tokens)


class Falso:
    def __init__(self, decidir):
        self.decidir = decidir
        self.pedidos = []

    def __call__(self, pedido, um):
        self.pedidos.append(pedido)
        return self.decidir(pedido, len(self.pedidos))


class NumRepo(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.git("init", "-q")
        self.escrever("bom: escolha com cuidado #{{NUMBER}}")
        self.git("add", "prompt.md")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "base")
        self.casos = self.raiz / "casos"
        self.casos.mkdir()
        (self.casos / "um.json").write_text(json.dumps([CASO]), encoding="utf-8")

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.raiz, check=True, capture_output=True)

    def escrever(self, texto, nome="prompt.md"):
        (self.raiz / nome).write_text(texto, encoding="utf-8")

    def rodar(self, falso, arquivos=("prompt.md",), base="HEAD"):
        saida = io.StringIO()
        pedido = ensaio.Pedido(self.raiz, list(arquivos), base, self.casos)
        return ensaio.ensaiar(pedido, falso, saida), saida.getvalue()


def por_texto(pedido, _):
    return resposta("blocked" if "pior" in pedido else "easy-call")


class Ensaio(NumRepo):
    def test_prompt_atual_passa_e_nao_paga_duas_vezes_o_mesmo_texto(self):
        falso = Falso(por_texto)
        codigo, saida = self.rodar(falso)
        self.assertEqual(codigo, ensaio.PASSOU)
        self.assertEqual(len(falso.pedidos), 5)
        self.assertIn("PASSA pedido claro: antes 5/5, depois 5/5", saida)
        self.assertIn("sem mudança contra HEAD", saida)
        self.assertIn("Gasto: 5 execuções, US$ 0.0500, 500 tokens", saida)

    def test_prompt_piorado_falha_e_o_antes_continua_certo(self):
        self.escrever("pior #{{NUMBER}}")
        falso = Falso(por_texto)
        codigo, saida = self.rodar(falso)
        self.assertEqual(codigo, ensaio.FALHOU)
        self.assertEqual(len(falso.pedidos), 10)
        self.assertIn("FALHA pedido claro: antes 5/5, depois 0/5", saida)
        self.assertIn("campo tag veio 'blocked'", saida)
        self.assertIn("Gasto: 10 execuções, US$ 0.1000, 1000 tokens", saida)

    def test_um_erro_em_cinco_e_variacao(self):
        codigo, saida = self.rodar(Falso(lambda _, n: resposta("blocked" if n == 2 else "easy-call")))
        self.assertEqual(codigo, ensaio.PASSOU)
        self.assertIn("depois 4/5", saida)

    def test_no_meio_repete_mais_antes_de_decidir(self):
        falso = Falso(lambda _, n: resposta("blocked" if n in (1, 2) else "easy-call"))
        codigo, saida = self.rodar(falso)
        self.assertEqual(len(falso.pedidos), 10)
        self.assertEqual(codigo, ensaio.PASSOU)
        self.assertIn("depois 8/10", saida)

    def test_meio_que_persiste_fica_inconclusivo(self):
        falso = Falso(lambda _, n: resposta("blocked" if n in (1, 2, 6, 7) else "easy-call"))
        codigo, saida = self.rodar(falso)
        self.assertEqual(codigo, ensaio.INCONCLUSIVO)
        self.assertIn("INCONCLUSIVO pedido claro", saida)

    def test_metade_certa_e_defeito(self):
        falso = Falso(lambda _, n: resposta("blocked" if n in (1, 2, 6, 7, 8) else "easy-call"))
        codigo, saida = self.rodar(falso)
        self.assertEqual(codigo, ensaio.FALHOU)
        self.assertIn("depois 5/10", saida)

    def test_erro_do_agente_nao_vira_defeito_do_prompt(self):
        falso = Falso(lambda _, n: agente.Resposta(erro="sem credencial") if n == 3 else resposta())
        codigo, saida = self.rodar(falso)
        self.assertEqual(codigo, ensaio.NAO_ENSAIOU)
        self.assertEqual(len(falso.pedidos), 3)
        self.assertIn("sem credencial", saida)
        self.assertNotIn("FALHA", saida)
        self.assertIn("Gasto: 3 execuções, US$ 0.0200, 200 tokens; 1 sem custo informado", saida)

    def test_arquivo_sem_caso_nao_passa(self):
        self.escrever("x", "outro.md")
        falso = Falso(por_texto)
        codigo, saida = self.rodar(falso, ["outro.md"])
        self.assertEqual(codigo, ensaio.NAO_ENSAIOU)
        self.assertEqual(falso.pedidos, [])
        self.assertIn("outro.md: nenhum caso ligado", saida)

    def test_defeito_pesa_mais_que_arquivo_sem_caso(self):
        self.escrever("pior #{{NUMBER}}")
        self.escrever("x", "outro.md")
        codigo, _ = self.rodar(Falso(por_texto), ["outro.md", "prompt.md"])
        self.assertEqual(codigo, ensaio.FALHOU)

    def test_arquivo_que_passa_nao_esconde_o_arquivo_sem_caso(self):
        self.escrever("x", "outro.md")
        codigo, _ = self.rodar(Falso(por_texto), ["prompt.md", "outro.md"])
        self.assertEqual(codigo, ensaio.NAO_ENSAIOU)

    def test_texto_novo_nao_tem_antes(self):
        self.git("rm", "-q", "--cached", "prompt.md")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "tira")
        falso = Falso(por_texto)
        _, saida = self.rodar(falso)
        self.assertEqual(len(falso.pedidos), 5)
        self.assertIn("antes não existia", saida)

    def test_base_errada_recusa_sem_gastar(self):
        falso = Falso(por_texto)
        codigo, saida = self.rodar(falso, base="nao-existe")
        self.assertEqual(codigo, ensaio.NAO_ENSAIOU)
        self.assertEqual(falso.pedidos, [])
        self.assertIn("nao-existe", saida)

    def test_pedido_leva_o_texto_a_variavel_a_entrada_e_o_formato(self):
        falso = Falso(por_texto)
        self.rodar(falso)
        for trecho in ("cuidado #7", "pedido sintético", "Responda em JSON."):
            self.assertIn(trecho, falso.pedidos[0])
        self.assertNotIn("easy-call", falso.pedidos[0])

    def test_ensaio_que_ja_existe_e_apontado_e_nao_conta_como_passado(self):
        (self.casos / caso.EXISTENTES).write_text(
            json.dumps([{"alvo": ["ext.ts"], "comando": "python3 scripts/crew.py drill-chief"}]), encoding="utf-8"
        )
        self.escrever("x", "ext.ts")
        codigo, saida = self.rodar(Falso(por_texto), ["ext.ts"])
        self.assertEqual(codigo, ensaio.NAO_ENSAIOU)
        self.assertIn("python3 scripts/crew.py drill-chief", saida)


class Aviso(NumRepo):
    AVISO = "o texto de antes também falhava"

    def test_avisa_quando_o_defeito_ja_estava_no_texto_de_antes(self):
        self.escrever("outro texto")
        _, saida = self.rodar(Falso(lambda *_: resposta("blocked")))
        self.assertIn(self.AVISO, saida)

    def test_nao_avisa_em_regressao_texto_igual_ou_texto_que_passa(self):
        bom = Falso(lambda *_: resposta())
        ruim = Falso(lambda *_: resposta("blocked"))
        self.assertNotIn(self.AVISO, self.rodar(ruim)[1])
        for texto in ("aaa", "zzz pior"):
            self.escrever(texto)
            self.assertNotIn(self.AVISO, self.rodar(Falso(por_texto if "pior" in texto else bom.decidir))[1])
        self.escrever("zzz")
        self.assertNotIn(self.AVISO, self.rodar(bom)[1])

    def test_avisa_tambem_quando_o_texto_novo_vem_antes_na_ordem_alfabetica(self):
        self.escrever("aaa")
        self.assertIn(self.AVISO, self.rodar(Falso(lambda *_: resposta("blocked")))[1])

    def test_nao_avisa_quando_a_mudanca_consertou(self):
        self.escrever("novo")
        codigo, saida = self.rodar(Falso(lambda p, _: resposta("blocked" if "cuidado" in p else "easy-call")))
        self.assertEqual(codigo, ensaio.PASSOU)
        self.assertNotIn(self.AVISO, saida)

    def test_nao_avisa_quando_o_novo_fica_inconclusivo(self):
        self.escrever("novo")
        codigo, saida = self.rodar(
            Falso(lambda _, n: resposta("blocked" if n in (1, 2, 6, 7) or n > 10 else "easy-call"))
        )
        self.assertEqual(codigo, ensaio.INCONCLUSIVO)
        self.assertNotIn(self.AVISO, saida)

    def test_nao_avisa_quando_o_antes_era_so_inconclusivo(self):
        self.escrever("novo")
        codigo, saida = self.rodar(Falso(lambda _, n: resposta("blocked" if n <= 7 else "easy-call")))
        self.assertEqual(codigo, ensaio.FALHOU)
        self.assertIn("antes 3/5", saida)
        self.assertNotIn(self.AVISO, saida)

    def test_nao_avisa_quando_nao_havia_antes(self):
        self.git("rm", "-q", "--cached", "prompt.md")
        self.git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "tira")
        codigo, saida = self.rodar(Falso(lambda *_: resposta("blocked")))
        self.assertEqual(codigo, 1)
        self.assertNotIn(self.AVISO, saida)


class ErroNoMeio(NumRepo):
    def test_falha_ja_vista_nao_se_perde_quando_o_caso_seguinte_da_erro(self):
        (self.casos / "um.json").write_text(json.dumps([CASO, CASO | {"nome": "outro"}]), encoding="utf-8")
        falso = Falso(lambda _, n: resposta("blocked") if n <= 5 else agente.Resposta(erro="sem cota"))
        codigo, saida = self.rodar(falso)
        self.assertEqual(codigo, ensaio.FALHOU)
        self.assertIn("sem cota", saida)

    def test_falha_do_texto_novo_aparece_quando_o_lado_de_antes_da_erro(self):
        self.escrever("pior #{{NUMBER}}")
        falso = Falso(lambda _, n: resposta("blocked") if n <= 5 else agente.Resposta(erro="sem cota"))
        codigo, saida = self.rodar(falso)
        self.assertEqual(codigo, ensaio.FALHOU)
        self.assertIn("FALHA pedido claro: antes não medido, depois 0/5", saida)
        self.assertIn("campo tag veio 'blocked'", saida)

    def test_acerto_com_erro_depois_nao_passa(self):
        self.escrever("outro texto")
        falso = Falso(lambda _, n: resposta() if n <= 5 else agente.Resposta(erro="sem cota"))
        codigo, saida = self.rodar(falso)
        self.assertEqual(codigo, ensaio.NAO_ENSAIOU)
        self.assertIn("PASSA pedido claro: antes não medido, depois 5/5", saida)


class Limites(NumRepo):
    def test_codigos_de_saida_sao_os_documentados(self):
        codigos = (ensaio.PASSOU, ensaio.FALHOU, ensaio.NAO_ENSAIOU, ensaio.INCONCLUSIVO)
        self.assertEqual(codigos, (0, 1, 2, 3))

    def test_fronteiras_do_julgamento(self):
        casos = {(4, 5): 0, (3, 5): 3, (2, 5): 1, (8, 10): 0, (7, 10): 3, (6, 10): 3, (5, 10): 1}
        for (acertos, total), esperado in casos.items():
            self.assertEqual(ensaio.julgar(acertos, total), esperado, (acertos, total))

    def test_pasta_da_skill_vale_pelo_skill_md_e_caminho_de_fora_fica_como_veio(self):
        (self.raiz / "uma").mkdir()
        self.assertEqual(ensaio.normalizar(self.raiz, "uma"), "uma/SKILL.md")
        self.assertEqual(ensaio.normalizar(self.raiz, "./prompt.md"), "prompt.md")
        self.assertEqual(ensaio.normalizar(self.raiz, "../fora.md"), "../fora.md")

    def test_casos_de_todos_os_arquivos_entram(self):
        (self.casos / "a.json").write_text(json.dumps([CASO]), encoding="utf-8")
        (self.casos / caso.EXISTENTES).write_text("[]", encoding="utf-8")
        self.assertEqual(len(caso.carregar(self.casos)), 2)

    def test_comando_sem_caso_nao_chama_o_agente(self):
        with contextlib.redirect_stdout(io.StringIO()) as saida:
            codigo = __main__.main(["README.md", "--base", "HEAD"])
        self.assertEqual(codigo, 2)
        self.assertIn("Gasto: 0 execuções", saida.getvalue())

    def test_comando_acha_os_casos_do_repo_e_para_sem_credencial(self):
        with mock.patch.dict("os.environ"), contextlib.redirect_stdout(io.StringIO()) as saida:
            for nome in agente.CREDENCIAIS:
                os.environ.pop(nome, None)
            codigo = __main__.main([SELECAO, "--base", "HEAD"])
        self.assertEqual(codigo, 2)
        self.assertIn("falta a credencial do modelo", saida.getvalue())


class Conferencia(unittest.TestCase):
    def test_json_colado_em_outro_texto_e_lido(self):
        self.assertEqual(caso.conferir('```{"tag": "x"}```', {"campos": {"tag": ["x"]}}), [])

    def test_confere_campo_e_trechos(self):
        regras = {"campos": {"rota": ["nota"]}, "contem": ["porque"], "nao_contem": ["crew\\.py spawn"]}
        self.assertEqual(caso.conferir('antes {"rota": "nota", "m": "porque sim"} depois', regras), [])
        falhas = caso.conferir('{"rota": "fazer", "m": "crew.py spawn"}', regras)
        self.assertEqual(len(falhas), 3)

    def test_resposta_sem_json_falha(self):
        self.assertEqual(caso.conferir("não sei", {"campos": {"tag": ["x"]}}), ["a resposta não trouxe um JSON"])

    def test_caso_que_nao_confere_nada_e_recusado(self):
        for regras in ({}, {"campo": {"tag": ["x"]}}):
            with self.assertRaises(ValueError):
                caso.conferir("qualquer", regras)


class Catalogo(unittest.TestCase):
    def test_casos_do_repo_apontam_para_textos_que_existem_e_ficam_completos(self):
        casos = caso.carregar(caso.PASTA)
        self.assertTrue(casos)
        for um in casos:
            caso.conferir("{}", um["confere"])
            for alvo in um["alvo"]:
                texto = (RAIZ / alvo).read_text(encoding="utf-8")
                self.assertNotIn("{{", caso.montar(um, texto), um["nome"])
        for um in caso.existentes(caso.PASTA):
            for alvo in um["alvo"]:
                self.assertTrue((RAIZ / alvo).is_file(), alvo)

    def test_textos_do_revisor_de_escrita_apontam_o_ensaio_que_ja_existe(self):
        for alvo in ("perguntas.md", "identidade.md"):
            saida = io.StringIO()
            pedido = ensaio.Pedido(RAIZ, [f"docs/video/revisor/{alvo}"], "HEAD")
            self.assertEqual(ensaio.ensaiar(pedido, None, saida), ensaio.NAO_ENSAIOU)
            self.assertIn("python3 -m scripts.video comparar-revisores", saida.getvalue())

    def test_selecao_de_rota_tem_caso(self):
        self.assertTrue(caso.ligados(caso.carregar(caso.PASTA), SELECAO))


class Agente(unittest.TestCase):
    AMBIENTE = {
        "PATH": "/bin",
        "CLAUDE_CODE_OAUTH_TOKEN": "t",
        "GH_TOKEN": "g",
        "GITHUB_TOKEN": "g",
        "HOME": "/home/dono",
        "SSH_AUTH_SOCK": "/s",
        "X_SENHA": "s",
    }

    def chamar(self, saida, codigo=0, ambiente=None, pedido="oi"):
        vistos = {}

        def rodar(comando, **opcoes):
            vistos.update(opcoes, comando=comando)
            return subprocess.CompletedProcess(comando, codigo, saida, "")

        um = {"modelo": "claude-sonnet-5-6"}
        feito = agente.chamar(pedido, um, ambiente or self.AMBIENTE, rodar)
        return feito, vistos

    def test_agente_nao_recebe_credencial_de_publicar_nem_ferramenta(self):
        _, vistos = self.chamar(json.dumps({"result": "ok"}))
        env = vistos["env"]
        self.assertEqual(env["CLAUDE_CODE_OAUTH_TOKEN"], "t")
        for nome in ("GH_TOKEN", "GITHUB_TOKEN", "SSH_AUTH_SOCK", "X_SENHA"):
            self.assertNotIn(nome, env)
        self.assertNotEqual(env["HOME"], "/home/dono")
        self.assertEqual(vistos["cwd"], env["HOME"])
        comando = vistos["comando"]
        self.assertEqual(comando[comando.index("--tools") + 1], "")
        self.assertIn("--safe-mode", comando)
        self.assertEqual(comando[comando.index("--model") + 1], "claude-sonnet-5-6")
        self.assertEqual(vistos["input"], "oi")
        opcoes = tuple(vistos[nome] for nome in ("capture_output", "text", "check", "timeout", "encoding"))
        self.assertEqual(opcoes, (True, True, False, 300, "utf-8"))

    def test_arroba_nao_anexa_arquivo_e_volta_na_resposta(self):
        limpo = texto_ao_modelo.limpar("fala com @ana")
        feito, vistos = self.chamar(json.dumps({"result": limpo}), pedido="leia @~/segredo")
        self.assertNotIn("@", vistos["input"])
        self.assertEqual(texto_ao_modelo.voltar(vistos["input"]), "leia @~/segredo")
        self.assertEqual(feito.texto, "fala com @ana")

    def test_erro_longo_e_cortado_e_sem_texto_e_dito(self):
        longo, _ = self.chamar(json.dumps({"is_error": True, "result": "x" * 400}))
        self.assertEqual(len(longo.erro), 300)
        self.assertEqual(self.chamar(json.dumps({"is_error": True}))[0].erro, "erro sem texto")

    def test_le_texto_custo_e_tokens(self):
        uso = {"input_tokens": 1, "cache_creation_input_tokens": 2, "cache_read_input_tokens": 3, "output_tokens": 4}
        feito, _ = self.chamar(json.dumps({"result": "ok", "total_cost_usd": 0.5, "usage": uso}))
        self.assertEqual((feito.texto, feito.custo, feito.tokens, feito.erro), ("ok", 0.5, 10, ""))

    def test_sem_custo_nem_uso_fica_ausente(self):
        feito, _ = self.chamar(json.dumps({"result": "ok", "total_cost_usd": 0}))
        self.assertIsNone(feito.custo)
        self.assertIsNone(feito.tokens)

    def test_erros(self):
        self.assertIn("negado", self.chamar(json.dumps({"is_error": True, "result": "negado"}))[0].erro)
        self.assertIn("1", self.chamar("lixo", codigo=1)[0].erro)
        sem, vistos = self.chamar("", ambiente={"PATH": "/bin"})
        self.assertIn("CLAUDE_CODE_OAUTH_TOKEN", sem.erro)
        self.assertEqual((sem.chamou, vistos), (False, {}))


if __name__ == "__main__":
    unittest.main()
