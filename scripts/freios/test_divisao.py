import ast
import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from scripts.freios import autoria, divisao, divisao_md, divisao_python, principal, tamanho
from scripts.freios.apoio_de_teste import RepositorioTemporario, contexto_de_memoria
from scripts.freios.contexto import Achado
from scripts.freios.orcamento import tokens

TETO = 20000


def funcao(nome, corpo_em_bytes, usa=()):
    chamadas = "".join(f"    {outro}()\n" for outro in usa)
    return f"def {nome}():\n{chamadas}    return \"{'a' * corpo_em_bytes}\"\n\n\n"


def precos():
    return (
        "import os\n\n\n"
        + funcao("converter_moeda", 6000)
        + funcao("arredondar_moeda", 2000, ["converter_moeda"])
        + "class Desconto:\n    def aplicar(self):\n        arredondar_moeda()\n        return \"" + "b" * 11000 + "\"\n\n\n"
        + funcao("fechar", 8000, ["arredondar_moeda", "Desconto"])
        + "def main():\n    fechar()\n    Desconto()\n\n\nif __name__ == \"__main__\":\n    main()\n"
    )


def plano_de(fonte, caminho="pasta/precos.py", outros=None):
    modulo = divisao_md if caminho.endswith(".md") else divisao_python
    ctx = contexto_de_memoria({caminho: fonte, **(outros or {})})
    return divisao.planejar(ctx, caminho, modulo.blocos(fonte.encode()))


def definidos(no):
    if isinstance(no, (ast.FunctionDef, ast.ClassDef)):
        return [no.name]
    if isinstance(no, ast.Assign):
        return [alvo.id for alvo in no.targets if isinstance(alvo, ast.Name)]
    return []


def importacoes(fonte, plano):
    nos = ast.parse(fonte).body
    onde = {nome: d.arquivo for d in plano.destinos for b in d.blocos for nome in [b.nome.removeprefix("class ")] if nome}
    grafo = {d.arquivo: set() for d in plano.destinos}
    for no in nos:
        usados = {onde[u.id] for u in ast.walk(no) if isinstance(u, ast.Name) and u.id in onde}
        for nome in definidos(no):
            grafo[onde[nome]] |= usados - {onde[nome]}
    return grafo


def tem_circulo(grafo):
    visitados = set()

    def descer(no, caminho):
        if no in caminho:
            return True
        if no in visitados:
            return False
        visitados.add(no)
        return any(descer(outro, caminho | {no}) for outro in grafo[no])

    return any(descer(no, frozenset()) for no in grafo)


class DivisaoDePython(unittest.TestCase):
    def setUp(self):
        self.fonte = precos()
        self.plano = plano_de(self.fonte)

    def test_cada_bloco_vai_para_um_so_destino(self):
        todos = divisao_python.blocos(self.fonte.encode())
        entregues = [b.inicio for d in self.plano.destinos for b in d.blocos]
        self.assertEqual(sorted(entregues), [b.inicio for b in todos])

    def test_os_tokens_somam_o_total(self):
        self.assertEqual(sum(d.tokens for d in self.plano.destinos), tokens(self.fonte.encode()))

    def test_nao_cria_import_em_circulo(self):
        grafo = importacoes(self.fonte, self.plano)
        self.assertFalse(tem_circulo(grafo), grafo)
        original = self.plano.destinos[-1].arquivo
        self.assertFalse([a for a, usa in grafo.items() if original in usa], grafo)

    def test_todo_arquivo_cabe_no_teto(self):
        self.assertGreater(len(self.plano.destinos), 1)
        for destino in self.plano.destinos:
            self.assertLessEqual(destino.tokens, TETO // 4, destino.arquivo)
        self.assertEqual(self.plano.destinos[-1].arquivo, "precos.py")

    def test_nome_nunca_repete_arquivo_que_existe(self):
        novos = [d.arquivo for d in self.plano.destinos[:-1]]
        ocupados = {f"pasta/{nome}": "x = 1\n" for nome in novos}
        ocupados.update({f"pasta/test_{nome}": "x = 1\n" for nome in novos})
        outros = [d.arquivo for d in plano_de(self.fonte, outros=ocupados).destinos[:-1]]
        self.assertTrue(outros)
        self.assertFalse(set(outros) & set(novos), outros)
        self.assertEqual(len(outros), len(set(outros)))

    def test_bloco_que_sozinho_passa_aparece_com_as_partes(self):
        metodos = "".join(f"    def passo_{n}(self):\n        return \"{'c' * 8000}\"\n\n" for n in range(3))
        fonte = "class Gigante:\n" + metodos + "\n" + funcao("ajudar", 100)
        texto = divisao.escrever(plano_de(fonte))
        self.assertIn("class Gigante sozinho não cabe no teto", texto)
        for n in range(3):
            self.assertIn(f"passo_{n}", texto)

    def test_quem_se_usa_nos_dois_sentidos_fica_no_mesmo_arquivo(self):
        fonte = funcao("ida", 9000, ["volta"]) + funcao("volta", 9000, ["ida"]) + funcao("solta", 9000)
        juntos = [{b.nome for b in d.blocos} for d in plano_de(fonte).destinos]
        self.assertTrue(any({"ida", "volta"} <= nomes for nomes in juntos), juntos)

    def test_trecho_solto_que_sozinho_passa_e_apontado(self):
        fonte = funcao("ajudar", 100) + "print('" + "d" * 25000 + "')\n"
        self.assertIn("o trecho da linha 3 sozinho não cabe no teto", divisao.escrever(plano_de(fonte)))

    def test_o_texto_diz_o_que_mover_primeiro_e_os_testes(self):
        teste = "class TesteDeMoeda:\n    def x(self):\n        precos.converter_moeda()\n"
        texto = divisao.escrever(plano_de(self.fonte, outros={"pasta/test_precos.py": teste}))
        self.assertIn("Divisão sugerida:", texto)
        self.assertIn("Mova primeiro: ", texto)
        self.assertIn("class TesteDeMoeda vai para test_precos_", texto)


def classe(nome, corpo_em_bytes):
    return f"class {nome}:\n    def x(self):\n        return \"{'a' * corpo_em_bytes}\"\n\n\n"


class GrupoClaroOuNao(unittest.TestCase):
    def texto(self, fonte, caminho="pasta/precos.py"):
        return divisao.escrever(plano_de(fonte, caminho))

    def assert_sem_sugestao(self, texto):
        self.assertIn("Não achei divisão clara", texto)
        self.assertNotIn("Divisão sugerida", texto)
        self.assertNotIn("Mova primeiro", texto)
        self.assertNotIn("precos_", texto)

    def test_um_assunto_por_arquivo_e_sugerido(self):
        texto = self.texto(classe("Desconto", 11000) + classe("Moeda", 11000))
        self.assertIn("Divisão sugerida", texto)
        self.assertNotIn("Não achei", texto)

    def test_assuntos_sem_ligacao_juntos_so_para_caber_nao_sao_sugeridos(self):
        nomes = "frete cupom nota estoque boleto cliente banner agenda".split()
        fonte = "".join(funcao(nome, 3500) for nome in nomes)
        self.assert_sem_sugestao(self.texto(fonte))

    def test_nome_de_um_pedaco_pequeno_nao_vale(self):
        fonte = (funcao("frete", 500) + funcao("ler", 9000, ["frete"]) + funcao("gravar", 9000, ["ler"])
                 + funcao("outra", 15000))
        self.assert_sem_sugestao(self.texto(fonte))

    def test_bloco_solto_que_entrou_so_para_caber_tira_a_clareza_mesmo_com_bom_nome(self):
        fonte = funcao("frete", 4900) + funcao("cupom", 4000) + funcao("main", 17000) + "main()\n"
        plano = plano_de(fonte)
        self.assertEqual([b.nome for b in plano.destinos[0].blocos], ["frete", "cupom"])
        self.assertTrue(divisao.representa(["frete"], plano.destinos[0].blocos))
        self.assert_sem_sugestao(divisao.escrever(plano))

    def test_sem_divisao_clara_mostra_quem_usa_quem_e_e_curta(self):
        fonte = "".join(funcao(f"passo{n}", 1500, [f"passo{n - 1}"] if n else []) for n in range(20))
        texto = self.texto(fonte)
        self.assert_sem_sugestao(texto)
        self.assertIn("passo19 (", texto)
        self.assertIn("usa passo18", texto)
        self.assertIn("o que cada um usa", texto)
        self.assertIn("e mais 12 blocos", texto)
        self.assertLessEqual(len(texto.splitlines()), 11)

    def test_ligacao_so_entre_blocos_nao_mostrados_nao_e_anunciada(self):
        grandes = "".join(funcao(f"{nome}", 3000) for nome in "frete cupom estoque boleto cliente banner agenda rota".split())
        texto = self.texto(grandes + funcao("apoio", 10) + funcao("enfeite", 10, ["apoio"]))
        self.assert_sem_sugestao(texto)
        self.assertNotIn(" usa ", texto.replace("cada um usa", ""))
        self.assertIn("nenhum destes se liga a outro", texto)

    def test_secoes_sem_ligacao_no_mesmo_arquivo_nao_sao_sugeridas(self):
        titulos = "Contrato Frete Cupom Estoque Boleto Cliente Banner Agenda".split()
        fonte = "# Guia\n\n" + "".join(f"## {t}\n\n{'a' * 3500}\n\n" for t in titulos)
        texto = self.texto(fonte, "docs/guia.md")
        self.assertIn("Não achei divisão clara", texto)
        self.assertNotIn("Índice para", texto)
        self.assertIn("nenhum destes se liga a outro", texto)

    def test_palavra_sem_assunto_nao_vira_nome(self):
        fonte = "# Retro\n\n" + "".join(f"## {t}\n\n{'a' * 12000}\n\n" for t in ("O que foi medido", "Board"))
        texto = self.texto(fonte, "docs/retro.md")
        self.assertIn("retro-medido.md", texto)

    def test_secao_de_markdown_da_o_nome_pelo_titulo(self):
        fonte = "# Retro\n\n" + "".join(f"## {t}\n\n{'a' * 12000}\n\n" for t in ("As nove etapas", "Board"))
        self.assertIn("retro-nove-etapas.md", self.texto(fonte, "docs/retro.md"))


class AgrupamentoSemCirculo(unittest.TestCase):
    def setUp(self):
        fonte = funcao("par_base", 10) + funcao("meio", 10, ["par_base"]) + funcao("par_topo", 10, ["meio"])
        self.grupos = divisao.Grupos(divisao_python.blocos(fonte.encode()), (TETO, 1000))

    def test_nao_junta_as_pontas_de_uma_corrente(self):
        self.assertFalse(self.grupos.juntar(2, 0))

    def test_junta_vizinhos_diretos(self):
        self.assertTrue(self.grupos.juntar(1, 0))

    def test_comecos_iguais_nao_criam_circulo(self):
        self.grupos.juntar_os_parecidos()
        self.assertEqual(sorted(self.grupos.membros), [0, 1, 2])


class DivisaoDeMarkdown(unittest.TestCase):
    def setUp(self):
        self.fonte = "# Notas\n\n" + "".join(f"## {t}\n\n{'a' * 9000}\n\n" for t in ("Vídeo", "Voz e som", "Board"))
        self.plano = plano_de(self.fonte, "wiki/notas.md", {"wiki/notas-video.md": "x"})

    def test_divide_por_secao_e_sugere_o_indice(self):
        texto = divisao.escrever(self.plano)
        self.assertIn("Índice para o notas.md:", texto)
        for destino in self.plano.destinos[:-1]:
            self.assertIn(f"]({destino.arquivo})", texto)
        self.assertNotIn("notas-video.md", [d.arquivo for d in self.plano.destinos])

    def test_os_tokens_somam_e_todos_cabem(self):
        self.assertEqual(sum(d.tokens for d in self.plano.destinos), tokens(self.fonte.encode()))
        self.assertTrue(all(d.tokens <= TETO // 4 for d in self.plano.destinos))


class NaFalha(unittest.TestCase):
    def saida(self, caminho, conteudo, teto_na_main=None):
        repo = RepositorioTemporario()
        self.addCleanup(repo.limpar)
        base = "nenhuma"
        if teto_na_main:
            repo.adicionar(caminho, teto_na_main)
            repo.commitar("antes")
            base = "main"
            repo.git("checkout", "-q", "-b", "outra")
        repo.adicionar(caminho, conteudo)
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            codigo = principal.main(["--tudo", "--so", "tamanho", "--raiz", str(repo.raiz), "--base", base])
        return codigo, saida.getvalue()

    def test_a_falha_propoe_a_divisao(self):
        codigo, saida = self.saida("precos.py", precos())
        self.assertEqual(codigo, 1)
        self.assertIn("Divisão sugerida:", saida)

    def test_o_caso_piorou_tambem_recebe(self):
        codigo, saida = self.saida("precos.py", precos() + "X = 1\n", teto_na_main=precos())
        self.assertEqual(codigo, 1)
        self.assertIn("piorou", saida)
        self.assertIn("Divisão sugerida:", saida)

    def test_mensagem_com_coautor_mostra_a_falha_e_o_conserto(self):
        saida = io.StringIO()
        with tempfile.TemporaryDirectory() as pasta, contextlib.redirect_stdout(saida):
            mensagem = Path(pasta) / "msg.txt"
            mensagem.write_text("ajuste\n\nCo-authored-by: A <a@example.com>\n", encoding="utf-8")
            codigo = principal.main(["--mensagem", str(mensagem)])
        self.assertEqual(codigo, 1)
        self.assertIn("a mensagem deste commit tem Co-authored-by", saida.getvalue())
        self.assertIn(f"Conserto: {autoria.CONSERTO}", saida.getvalue())

    def test_erro_de_sintaxe_cai_nos_passos_gerais(self):
        codigo, saida = self.saida("ruim.py", "def (:\n" + "a" * 30000)
        self.assertEqual(codigo, 1)
        self.assertIn("Liste os grupos do arquivo", saida)
        self.assertNotIn("Divisão sugerida", saida)

    def test_js_fica_com_os_passos_gerais(self):
        codigo, saida = self.saida("a.js", "const a = 1;\n" * 2000)
        self.assertEqual(codigo, 1)
        self.assertNotIn("Divisão sugerida", saida)

    def test_arquivo_ilegivel_nao_derruba_o_freio(self):
        ctx = contexto_de_memoria({"a.py": "x"})
        ctx.leitor = lambda entrada: (_ for _ in ()).throw(OSError("sumiu"))
        self.assertIsNone(tamanho.propor(ctx, Achado(tamanho.ID, "a.py", "d")))

    def test_markdown_sem_titulo_fica_com_os_passos_gerais(self):
        ctx = contexto_de_memoria({"a.md": "a" * 29200})
        self.assertIsNone(divisao.propor(ctx, "a.md"))

    def test_quem_passa_nao_calcula_a_proposta(self):
        chamadas = []
        original = divisao.planejar
        divisao.planejar = lambda *args: chamadas.append(args)
        self.addCleanup(setattr, divisao, "planejar", original)
        codigo, _ = self.saida("a.py", "x = 1\n")
        self.assertEqual((codigo, chamadas), (0, []))


if __name__ == "__main__":
    unittest.main()
