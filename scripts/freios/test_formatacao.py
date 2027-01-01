import os
import shutil
import subprocess
import types
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.freios import formatacao, principal, sem_pulo
from scripts.freios.contexto import RAIZ_PADRAO
from scripts.freios.git import montar_contexto
from scripts.freios.test_ganchos import SH, clone_novo

MODULOS = RAIZ_PADRAO / "scripts/freios/node_modules"
TEM = SH and shutil.which("ruff") and (MODULOS / ".bin").is_dir()
TORTO = "x = {  'a':1 }\n"
CERTO = 'x = {"a": 1}\n'
TS_TORTO = "export const  a = {b:1}\n"
TS_CERTO = "export const a = { b: 1 };\n"


class Clone:
    def __init__(self, teste, modulos=True):
        self.repo = clone_novo(teste)
        if modulos:
            os.symlink(MODULOS, self.repo.raiz / "scripts/freios/node_modules")
        self.repo.git("config", "core.hooksPath", ".githooks")

    def commit(self, *args):
        feito = subprocess.run(
            ["git", "commit", "-m", "tentativa", *args],
            cwd=self.repo.raiz,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        return feito.returncode, feito.stdout + feito.stderr

    def disco(self, caminho):
        return (self.repo.raiz / caminho).read_text(encoding="utf-8")

    def gravado(self, caminho):
        return self.repo.git("show", f"HEAD:{caminho}")

    def estado(self):
        return self.repo.git("status", "--porcelain", "--untracked-files=no")

    def base(self, caminho, conteudo):
        self.repo.adicionar(caminho, conteudo)
        self.repo.git("-c", "core.hooksPath=/dev/null", "commit", "-qm", caminho)


@unittest.skipUnless(TEM, "sh, ruff e oxfmt são necessários")
class NoCommit(unittest.TestCase):
    def test_arquivo_torto_entra_formatado_e_o_disco_acompanha(self):
        clone = Clone(self)
        clone.repo.adicionar("a.py", TORTO)
        clone.repo.adicionar("b.ts", TS_TORTO)
        codigo, saida = clone.commit()
        self.assertEqual(codigo, 0, saida)
        self.assertIn("formatei a.py", saida)
        self.assertIn("formatei b.ts", saida)
        self.assertEqual((clone.gravado("a.py"), clone.disco("a.py")), (CERTO, CERTO))
        self.assertEqual((clone.gravado("b.ts"), clone.disco("b.ts")), (TS_CERTO, TS_CERTO))
        self.assertEqual(clone.estado(), "")

    def test_as_conferencias_leem_o_que_foi_formatado(self):
        clone = Clone(self)
        clone.repo.adicionar("a.py", TORTO)
        clone.repo.adicionar("b.py", TORTO)
        ctx = montar_contexto(clone.repo.raiz, "commit", "main")
        formatacao.formatar(ctx)
        for entradas in (ctx.alvos, ctx.universo, ctx.arquivos.values()):
            lidos = {e.caminho: (ctx.ler(e), e.sha) for e in entradas if e.caminho in ("a.py", "b.py")}
            no_indice = clone.repo.git("rev-parse", ":a.py").strip()
            self.assertEqual(lidos, {nome: (CERTO.encode(), no_indice) for nome in ("a.py", "b.py")})

    def test_parte_fora_do_stage_fica_intacta_no_disco(self):
        clone = Clone(self)
        clone.repo.adicionar("a.py", TORTO)
        no_disco = TORTO + "y  =  'fora do stage'\n"
        clone.repo.escrever("a.py", no_disco)
        codigo, saida = clone.commit()
        self.assertEqual(codigo, 0, saida)
        self.assertEqual(clone.gravado("a.py"), CERTO)
        self.assertEqual(clone.disco("a.py"), no_disco)
        self.assertIn("o disco ficou como estava", saida)

    def test_commit_com_arquivo_e_commit_a_nao_deixam_sobra_no_indice(self):
        for argumentos in (("a.py",), ("-a",)):
            with self.subTest(argumentos=argumentos):
                clone = Clone(self)
                clone.base("a.py", "x = 0\n")
                clone.base("outro.py", "z = 0\n")
                clone.repo.escrever("a.py", TORTO)
                if argumentos == ("a.py",):
                    clone.repo.adicionar("outro.py", "z  =  1\n")
                codigo, saida = clone.commit(*argumentos)
                self.assertEqual(codigo, 0, saida)
                self.assertEqual((clone.gravado("a.py"), clone.disco("a.py")), (CERTO, CERTO))
                self.assertEqual(clone.estado(), "M  outro.py\n" if argumentos == ("a.py",) else "")
                if argumentos == ("a.py",):
                    self.assertEqual(clone.repo.git("show", ":outro.py"), "z  =  1\n")

    def test_renomeado_apagado_link_e_bit_de_execucao(self):
        clone = Clone(self)
        clone.base("velho.py", "a = 1\nb = 2\nc = 3\nd = 4\n")
        clone.base("sai.py", "s = 1\n")
        clone.repo.git("mv", "velho.py", "novo.py")
        clone.repo.adicionar("novo.py", "a = 1\nb = 2\nc = 3\nd  =  4\n")
        clone.repo.git("rm", "-q", "sai.py")
        clone.repo.adicionar_link("atalho.py", "novo.py")
        clone.repo.adicionar("roda.py", TORTO)
        clone.repo.git("update-index", "--chmod=+x", "roda.py")
        codigo, saida = clone.commit()
        self.assertEqual(codigo, 0, saida)
        arvore = clone.repo.git("ls-tree", "-r", "HEAD")
        self.assertRegex(arvore, r"100755 blob \w+\troda\.py")
        self.assertRegex(arvore, r"120000 blob \w+\tatalho\.py")
        self.assertNotIn("sai.py", arvore)
        self.assertEqual(clone.gravado("novo.py"), "a = 1\nb = 2\nc = 3\nd = 4\n")

    def test_o_que_passaria_de_um_teto_nao_e_formatado(self):
        item = "'a',"
        casos = {
            "bytes.py": "".join(f"v{n} = [{item * 3}]\n" for n in range(880)),
            "linhas.py": "".join(f"def f{n}():\n    pass\n" for n in range(340)),
            "funcao.py": "def f(x):\n" + "    x[0] = 1; x[1] = 2\n" * 40 + "    return x\n",
        }
        for caminho, conteudo in casos.items():
            with self.subTest(caminho=caminho):
                clone = Clone(self)
                clone.repo.adicionar(caminho, conteudo)
                codigo, saida = clone.commit()
                self.assertEqual(codigo, 0, saida)
                self.assertIn(f"não formatei {caminho}", saida)
                self.assertIn("divida", saida)
                self.assertEqual((clone.gravado(caminho), clone.disco(caminho)), (conteudo, conteudo))

    def test_erro_de_sintaxe_continua_barrado(self):
        clone = Clone(self)
        clone.repo.adicionar("a.py", "x = (\n")
        codigo, saida = clone.commit()
        self.assertEqual(codigo, 1, saida)
        self.assertIn("✗ sintaxe", saida)
        self.assertEqual(clone.disco("a.py"), "x = (\n")

    def test_sem_a_ferramenta_diz_que_nao_formatou(self):
        clone = Clone(self, modulos=False)
        clone.repo.adicionar("b.ts", TS_TORTO)
        codigo, saida = clone.commit()
        self.assertEqual(codigo, 0, saida)
        self.assertIn("NÃO formatei b.ts", saida)
        self.assertIn("rode python3 -m scripts.freios.dependencias", saida)
        self.assertNotIn("npm ci", saida)
        self.assertEqual(clone.gravado("b.ts"), TS_TORTO)

    def test_instalacao_propria_sem_o_oxfmt_manda_o_npm_ci(self):
        clone = Clone(self, modulos=False)
        (clone.repo.raiz / "scripts/freios/node_modules").mkdir()
        clone.repo.adicionar("b.ts", TS_TORTO)
        codigo, saida = clone.commit()
        self.assertEqual(codigo, 0, saida)
        self.assertIn("rode npm ci --prefix scripts/freios", saida)

    def test_modelo_html_dentro_do_ts_nao_e_reescrito(self):
        clone = Clone(self)
        modelo = "export const a = (html) => html`<p>x    y</p>`;\nexport const b = (css) => css`a{color:red}`;\n"
        clone.repo.adicionar("m.ts", modelo)
        codigo, saida = clone.commit()
        self.assertEqual(codigo, 0, saida)
        self.assertEqual(clone.gravado("m.ts"), modelo)

    def test_no_merge_com_conflito_nao_reformata_o_que_veio_dos_outros(self):
        clone = Clone(self)
        clone.base("a.py", "x = 0\n")
        clone.repo.git("checkout", "-qb", "ramo")
        clone.base("a.py", "x = 1\n")
        clone.repo.git("checkout", "-q", "main")
        clone.base("a.py", "x = 2\n")
        clone.base("da_main.py", TORTO)
        clone.repo.git("checkout", "-q", "ramo")
        subprocess.run(["git", "merge", "main"], cwd=clone.repo.raiz, capture_output=True, check=False)
        clone.repo.adicionar("a.py", "x = 3\n")
        codigo, saida = clone.commit()
        self.assertEqual(codigo, 0, saida)
        self.assertIn("não formatei", saida)
        self.assertEqual(clone.gravado("da_main.py"), TORTO)


@unittest.skipUnless(TEM, "sh, ruff e oxfmt são necessários")
class NoCI(unittest.TestCase):
    def setUp(self):
        self.clone = Clone(self)
        self.clone.base("antigo.py", TORTO)
        self.clone.repo.git("checkout", "-qb", "pr")

    def rodar(self):
        feito = subprocess.run(
            ["python3", "scripts/freios/freios.py", "--tudo", "--so", formatacao.ID, "--base", "main"],
            cwd=self.clone.repo.raiz,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        return feito.returncode, feito.stdout + feito.stderr

    def test_reprova_o_torto_da_pr_sem_reescrever_e_diz_o_comando(self):
        self.clone.base("novo.py", TORTO)
        self.clone.base("com espaco.ts", TS_TORTO)
        codigo, saida = self.rodar()
        self.assertEqual(codigo, 1, saida)
        self.assertIn("ruff format --config scripts/freios/ruff.toml novo.py", saida)
        self.assertIn("-c scripts/freios/oxfmtrc.json 'com espaco.ts'", saida)
        self.assertNotIn("antigo.py", saida)
        self.assertEqual(self.clone.disco("novo.py"), TORTO)

    def test_passa_o_certo_e_o_aviso_de_tamanho_nao_reprova(self):
        self.clone.base("novo.py", CERTO)
        self.clone.base("grande.py", "".join(f"def f{n}():\n    pass\n" for n in range(340)))
        codigo, saida = self.rodar()
        self.assertEqual(codigo, 0, saida)
        self.assertIn("grande.py", saida)

    def base_sem_formatador(self):
        self.clone.repo.git("checkout", "-q", "main")
        self.clone.repo.git("rm", "-q", "--cached", "scripts/freios/formatacao.py")
        self.clone.repo.git("-c", "core.hooksPath=/dev/null", "commit", "-qm", "base sem formatador")
        self.clone.repo.git("checkout", "-q", "-B", "pr")

    def test_pr_que_saiu_antes_do_formatador_so_e_avisada(self):
        self.base_sem_formatador()
        self.clone.base("novo.py", TORTO)
        codigo, saida = self.rodar()
        self.assertEqual(codigo, 0, saida)
        self.assertIn("antes do formatador", saida)
        self.assertNotIn("fora do formato", saida)
        self.assertEqual(sem_pulo.pulos(saida), [])

    def test_pr_antiga_que_trouxe_a_main_volta_a_ser_cobrada(self):
        self.base_sem_formatador()
        self.clone.base("novo.py", TORTO)
        self.clone.repo.git("checkout", "-q", "main")
        self.clone.repo.git("add", "scripts/freios/formatacao.py")
        self.clone.repo.git("-c", "core.hooksPath=/dev/null", "commit", "-qm", "chega o formatador")
        self.clone.repo.git("checkout", "-q", "pr")
        self.clone.repo.git("-c", "core.hooksPath=/dev/null", "merge", "--no-edit", "-q", "main")
        codigo, saida = self.rodar()
        self.assertEqual(codigo, 1, saida)
        self.assertIn("fora do formato: novo.py", saida)

    def test_sem_a_ferramenta_reprova_no_ci(self):
        (self.clone.repo.raiz / "scripts/freios/node_modules").unlink()
        self.clone.base("novo.ts", TS_CERTO)
        with mock.patch.dict(os.environ, {"CI": "true"}):
            codigo, saida = self.rodar()
        self.assertEqual(codigo, 1, saida)
        self.assertIn("NÃO formatei novo.ts", saida)

    def conferir_de_fora(self, no_codigo, no_projeto):
        codigo, projeto = Clone(self, modulos=no_codigo).repo.raiz, self.clone.repo.raiz
        if not no_projeto:
            (projeto / "scripts/freios/node_modules").unlink()
        feito = subprocess.run(
            ["python3", "-I", codigo / "scripts/freios/freios.py", "--tudo", "--so", formatacao.ID, "--base", "main"]
            + ["--raiz", projeto.name],
            cwd=projeto.parent,
            env={**os.environ, "CI": "true"},
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        return feito.returncode, feito.stdout + feito.stderr

    def cobra_so_o_torto(self, no_codigo, no_projeto):
        self.clone.base("certo.ts", TS_CERTO)
        self.clone.base("torto.ts", TS_TORTO)
        codigo, saida = self.conferir_de_fora(no_codigo, no_projeto)
        self.assertEqual(codigo, 1, saida)
        self.assertIn("fora do formato: torto.ts\n", saida)
        self.assertNotIn("NÃO formatei", saida)
        self.assertNotIn("certo.ts", saida)

    def test_com_a_raiz_em_outra_pasta_usa_o_oxfmt_ao_lado_do_codigo(self):
        self.cobra_so_o_torto(no_codigo=True, no_projeto=False)

    def test_sem_oxfmt_ao_lado_do_codigo_usa_o_do_projeto(self):
        self.cobra_so_o_torto(no_codigo=False, no_projeto=True)

    def test_com_a_raiz_em_outra_pasta_e_sem_oxfmt_em_nenhuma_reprova_com_o_motivo(self):
        self.clone.base("certo.ts", TS_CERTO)
        codigo, saida = self.conferir_de_fora(False, False)
        self.assertEqual(codigo, 1, saida)
        self.assertIn("NÃO formatei certo.ts: oxfmt não está instalado", saida)


@unittest.skipUnless(TEM, "sh, ruff e oxfmt são necessários")
class EmLote(unittest.TestCase):
    def preparar(self, arquivos):
        clone = Clone(self)
        for caminho, conteudo in arquivos.items():
            clone.repo.adicionar(caminho, conteudo)
        return clone, montar_contexto(clone.repo.raiz, "commit", "main")

    def test_um_processo_do_ruff_e_um_do_oxfmt_por_commit(self):
        arquivos = {f"a{n}.py": TORTO for n in range(3)} | {f"b{n}.ts": TS_TORTO for n in range(3)}
        clone, ctx = self.preparar(arquivos)
        with mock.patch.object(formatacao.subprocess, "run", wraps=subprocess.run) as rodou:
            formatacao.formatar(ctx)
        programas = sorted(Path(c.args[0][0]).name for c in rodou.call_args_list if c.args[0][0] != "git")
        self.assertEqual(programas, ["oxfmt", "ruff"])
        self.assertEqual((clone.disco("a2.py"), clone.disco("b2.ts")), (CERTO, TS_CERTO))

    def test_erro_de_sintaxe_num_arquivo_nao_impede_os_outros(self):
        arquivos = {"a.py": TORTO, "ruim.py": "x = (\n", "b.ts": TS_TORTO, "ruim.ts": "const = (\n"}
        clone, ctx = self.preparar(arquivos)
        saida = "\n".join(formatacao.formatar(ctx))
        self.assertEqual((clone.disco("a.py"), clone.disco("b.ts")), (CERTO, TS_CERTO))
        self.assertIn("NÃO formatei ruim.py", saida)
        self.assertIn("NÃO formatei ruim.ts", saida)

    def test_formatador_morto_sem_mensagem_reprova_em_lote_e_sozinho(self):
        morto = Path(tempfile.mkdtemp()) / "morto"
        self.addCleanup(shutil.rmtree, morto.parent)
        morto.write_text("#!/bin/sh\nkill -9 $$\n", encoding="utf-8")
        morto.chmod(0o755)
        for nomes in (["a.ts"], ["a.ts", "b.ts"], ["a.py", "b.py"]):
            with self.subTest(nomes):
                _, ctx = self.preparar({nome: TS_TORTO if nome.endswith(".ts") else TORTO for nome in nomes})
                with (
                    mock.patch.object(formatacao.Formatador, "executavel", return_value=str(morto)),
                    mock.patch.object(formatacao, "_caminhos_da_pr", return_value=set(nomes)),
                    mock.patch.dict(os.environ, {"CI": "1"}),
                ):
                    detalhes = [achado.detalhe for achado in formatacao.verificar(ctx)]
                self.assertEqual(len(detalhes), len(nomes), detalhes)
                for detalhe in detalhes:
                    self.assertIn("saiu com -9", detalhe)

    def test_o_que_o_lote_pularia_vai_sozinho(self):
        arquivos = dict.fromkeys(["A.TS", "b.Js", "c.ts", ".jj/d.ts", ".svn/e.ts"], TS_TORTO)
        clone, ctx = self.preparar(arquivos)
        saida = formatacao.formatar(ctx)
        self.assertEqual(
            [linha.split(":")[0] for linha in saida if "NÃO" in linha], ["NÃO formatei A.TS", "NÃO formatei b.Js"]
        )
        for nome in ("c.ts", ".jj/d.ts", ".svn/e.ts"):
            self.assertEqual(clone.disco(nome), TS_CERTO, nome)
        for nome in ("A.TS", "b.Js"):
            self.assertNotIn(f"formatei {nome}", saida)

    def test_o_lote_da_o_mesmo_byte_que_um_arquivo_por_vez(self):
        python = [
            "a.py",
            "-x.py",
            "p [1]/[id].py",
            ".oculta/h.py",
            "dist/d.py",
            "scripts/crew.py",
            "node_modules/p/n.py",
        ]
        javascript = ["b.ts", "-y.ts", "p [1]/[id].ts", ".oculta/h.mjs", "dist/d.cjs", "c.js", "node_modules/p/n.mts"]
        variantes = ["{}", "\ufeff{}", "{}\r\n", "{}\n\n\n"]
        _, ctx = self.preparar({})
        for formatador in formatacao.FORMATADORES:
            eh_python = ".py" in formatador.extensoes
            caminhos, linha = (python, "x = {  'a':1 }") if eh_python else (javascript, "const  a = {b:1}")
            meus = {c: variantes[n % 4].format(linha).encode() for n, c in enumerate(caminhos)}
            um_a_um = {c: formatador.filtrar(ctx.raiz, c, v).stdout for c, v in meus.items()}
            self.assertEqual({c: d for c, (d, _) in formatador.em_lote(ctx.raiz, meus).items()}, um_a_um)


class SaidaEmOrdem(unittest.TestCase):
    def test_no_commit_as_verificacoes_rodam_juntas_e_saem_na_ordem(self):
        import threading
        import time

        juntas = threading.Barrier(2, timeout=5)

        class Falsa:
            def __init__(self, nome, espera):
                self.ID, self.espera = nome, espera

            def verificar(self, ctx):
                juntas.wait()
                time.sleep(self.espera)
                ctx.avisos.append(self.ID)
                return []

        ctx = types.SimpleNamespace(
            execucao="commit", avisos=[], sem_conferir={}, limites={"catraca": {"verificacoes": []}}
        )
        with (
            mock.patch.object(principal.novidade, "vale_para", return_value=False),
            mock.patch("builtins.print") as saida,
        ):
            principal.executar(ctx, [Falsa("lenta", 0.2), Falsa("rapida", 0)], False)
        self.assertEqual([c.args[0] for c in saida.call_args_list], ["✓ lenta", "✓ rapida"])
        self.assertEqual(ctx.avisos, ["lenta", "rapida"])


if __name__ == "__main__":
    unittest.main()
