import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from scripts.guias.__main__ import main
from scripts.guias.arvore import Falha
from scripts.guias.selecao import GUIAS, selecionar

CLI = """from scripts.video import medir, portao
from scripts.video.montar.base import Erro
from scripts.video.revisar import uso as revisar_uso

DO_LACO = {"revisar": revisar_uso, "portao": portao}


def escrever(texto):
    pass


def ajudante(args):
    return medir.medir(args)


def comando_medir(args):
    escrever("x")
    return ajudante(args)


def comando_montar(args):
    from scripts.video.montar.comando import montar
    try:
        return montar(args)
    except Erro:
        return 1


COMANDOS = {"medir": comando_medir, "montar": comando_montar, "pc": lambda args: portao.pc(args)}


def despachar(argv):
    if argv[:1] == ["gravar"]:
        from scripts.video.gravar import uso as gravar_uso
        return gravar_uso.main(argv[1:])
    if argv[:1] and argv[0] in DO_LACO:
        return DO_LACO[argv[0]].main(argv[1:])
"""

GUIA_CLI = """# Guia TEXTO-PRIVADO

`python -m scripts.video revisar <video>` e depois `montar parte.json`.
`montar` de novo, `gravar checar`, veja [o kit](kit.md) e `docs/comandos.md`.
Lê `~/NomePrivado/corte.json`, `/tmp/x/faixa.html` e ../../../../../fora.md.
O endereço é http://exemplo:1/?arquivo=interno.py e a página `/faixa.html`.
A cópia `~/scripts/video/interno.py` é de fora.
"""

GUIA_KIT = """Solto: `portao` não conta aqui. `kit.montar`, `solta.py`, `index.html`.
Testes em `scripts/video/montar/test_*.py`; a pasta `scripts/video/pasta`; nunca `scripts/`.
O módulo `python -m scripts.video.votar` e `scripts/passo.py`.
Largo demais: `scripts/video`. O molde `scripts/video/ki*` não desce.
"""

ARQUIVOS = {
    f"{GUIAS}/SKILL.md": GUIA_CLI,
    f"{GUIAS}/kit.md": GUIA_KIT,
    f"{GUIAS}/scripts/passo.py": "passo = 1\n",
    "docs/comandos.md": "comandos\n",
    "scripts/video/cli.py": CLI,
    "scripts/video/revisar/uso.py": "revisar = 1\n",
    "scripts/video/portao.py": "portao = 1\n",
    "scripts/video/medir.py": "medir = 1\n",
    "scripts/video/montar/base.py": "base = 1\n",
    "scripts/video/montar/comando.py": "montar = 1\n",
    "scripts/video/montar/test_comando.py": "teste = 1\n",
    "scripts/video/gravar/uso.py": "gravar = 1\n",
    "scripts/video/kit/montar.py": "kit = 1\n",
    "scripts/video/kit/solta.py": "solta = 1\n",
    "scripts/video/kit/faixa.html": "<p>faixa</p>\n",
    "scripts/video/kit/index.html": "<p>kit</p>\n",
    "scripts/video/outra/index.html": "<p>outra</p>\n",
    "scripts/video/pasta/dentro.py": "dentro = 1\n",
    "scripts/video/votar.py": "votar = 1\n",
    "scripts/video/interno.py": "interno = 1\n",
    "scripts/outro.py": "outro = 1\n",
}


class Repositorio(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.git("init", "-q", "-b", "main")
        for caminho, texto in ARQUIVOS.items():
            self.escrever(caminho, texto)
        self.gravar()
        self.git("tag", "antes")

    def git(self, *args):
        ambiente = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
        autor = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.hooksPath=/dev/null"]
        subprocess.run(["git", *autor, *args], cwd=self.raiz, env=ambiente, check=True, capture_output=True)

    def escrever(self, caminho, texto):
        alvo = self.raiz / caminho
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_text(texto, encoding="utf-8")

    def gravar(self):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "x")

    def selecionar(self):
        self.gravar()
        return selecionar(self.raiz, "antes")

    def mudar(self, *caminhos):
        for caminho in caminhos:
            self.escrever(caminho, ARQUIVOS.get(caminho, "") + "\n\n")
        return self.selecionar()

    def nomes(self, saida, grupo):
        return [item["arquivo"] for item in saida[grupo]]

    def motivos(self, saida, arquivo):
        item = next(item for item in saida["conferir"] if item["arquivo"] == arquivo)
        return {(guia["guia"].removeprefix(f"{GUIAS}/"), guia["motivo"]): guia["linhas"] for guia in item["guias"]}


class Selecao(Repositorio):
    def test_mudanca_alheia_nao_pede_revisao(self):
        saida = self.mudar(
            "scripts/outro.py", "scripts/video/montar/test_novo.py", "scripts/video/dados_de_teste/a.html"
        )
        self.assertEqual(saida["resultado"], "há guias a conferir")
        self.assertEqual(self.nomes(saida, "conferir"), ["scripts/video/montar/test_novo.py"])
        self.assertEqual(self.nomes(saida, "nada"), ["scripts/outro.py", "scripts/video/dados_de_teste/a.html"])

    def test_so_alheia_diz_nada_a_revisar(self):
        self.assertEqual(self.mudar("scripts/outro.py")["resultado"], "nada a revisar")

    def test_arquivo_sem_guia_e_cobertura_desconhecida(self):
        saida = self.mudar("scripts/video/interno.py", "scripts/video/cli.py", "scripts/video/montar/base.py")
        esperado = ["scripts/video/cli.py", "scripts/video/interno.py", "scripts/video/montar/base.py"]
        self.assertEqual(self.nomes(saida, "cobertura_desconhecida"), esperado)
        self.assertEqual(saida["resultado"], "cobertura desconhecida")
        self.assertEqual(saida["nada"], [])

    def test_citacoes_repetidas_viram_uma_por_guia_e_motivo(self):
        saida = self.mudar("scripts/video/montar/comando.py")
        self.assertEqual(
            self.motivos(saida, "scripts/video/montar/comando.py"), {("SKILL.md", "cita o comando montar"): [3, 4]}
        )

    def test_cada_forma_de_citar(self):
        casos = {
            "docs/comandos.md": ("SKILL.md", "cita o arquivo"),
            "scripts/video/revisar/uso.py": ("SKILL.md", "cita o comando revisar"),
            "scripts/video/gravar/uso.py": ("SKILL.md", "cita o comando gravar"),
            "scripts/video/kit/faixa.html": ("SKILL.md", "cita o arquivo"),
            "scripts/video/kit/montar.py": ("kit.md", "cita o módulo"),
            "scripts/video/kit/solta.py": ("kit.md", "cita o arquivo"),
            "scripts/video/votar.py": ("kit.md", "cita o módulo"),
            "scripts/video/pasta/dentro.py": ("kit.md", "cita a pasta"),
            "scripts/video/montar/test_comando.py": ("kit.md", "cita o padrão"),
            f"{GUIAS}/scripts/passo.py": ("kit.md", "cita o arquivo"),
            f"{GUIAS}/kit.md": ("SKILL.md", "cita o arquivo"),
        }
        saida = self.mudar(*casos)
        for arquivo, chave in casos.items():
            with self.subTest(arquivo):
                self.assertIn(chave, self.motivos(saida, arquivo))

    def test_comando_solto_so_conta_em_guia_que_cita_a_cli(self):
        saida = self.mudar("scripts/video/portao.py")
        self.assertEqual(self.nomes(saida, "superficie_sem_guia"), ["scripts/video/portao.py"])
        self.assertEqual(saida["nao_verificadas"], ["medir", "pc", "portao"])

    def test_comando_resolve_pela_funcao_auxiliar(self):
        saida = self.mudar("scripts/video/medir.py")
        self.assertEqual(self.nomes(saida, "superficie_sem_guia"), ["scripts/video/medir.py"])

    def test_nova_superficie_sem_guia(self):
        novas = ["scripts/video/nova/__main__.py", "scripts/video/nova/index.html"]
        saida = self.mudar(*novas, "scripts/video/nova/peca.js")
        self.assertEqual(self.nomes(saida, "superficie_sem_guia"), novas)
        self.assertEqual(self.nomes(saida, "cobertura_desconhecida"), ["scripts/video/nova/peca.js"])

    def test_pagina_antiga_de_nome_ambiguo_e_desconhecida(self):
        saida = self.mudar("scripts/video/kit/index.html")
        self.assertEqual(self.nomes(saida, "cobertura_desconhecida"), ["scripts/video/kit/index.html"])

    def test_renomear_acha_o_guia_pelo_nome_antigo(self):
        self.git("mv", "scripts/video/kit/solta.py", "scripts/video/kit/renomeada.py")
        saida = self.selecionar()
        self.assertEqual(saida["conferir"][0]["antes"], "scripts/video/kit/solta.py")
        self.assertIn(("kit.md", "cita o arquivo"), self.motivos(saida, "scripts/video/kit/renomeada.py"))

    def test_renomear_acha_o_guia_ja_atualizado_pelo_nome_novo(self):
        self.git("mv", "scripts/video/interno.py", "scripts/video/novo_nome.py")
        self.escrever(f"{GUIAS}/kit.md", GUIA_KIT + "`novo_nome.py`\n")
        self.assertIn("scripts/video/novo_nome.py", self.nomes(self.selecionar(), "conferir"))

    def test_renomear_de_dentro_para_fora_do_video_nao_vira_nada(self):
        self.git("mv", "scripts/video/interno.py", "scripts/interno.py")
        self.assertEqual(self.nomes(self.selecionar(), "cobertura_desconhecida"), ["scripts/interno.py"])

    def test_remover_arquivo_citado_pede_conferencia(self):
        self.git("rm", "-q", "scripts/video/kit/solta.py", "scripts/video/portao.py", "scripts/video/outra/index.html")
        self.escrever("scripts/video/cli.py", CLI.replace(', "portao": portao', ""))
        saida = self.selecionar()
        self.assertEqual(self.nomes(saida, "conferir"), ["scripts/video/kit/solta.py"])
        self.assertIn("scripts/video/portao.py", self.nomes(saida, "cobertura_desconhecida"))
        self.assertIn("scripts/video/outra/index.html", self.nomes(saida, "cobertura_desconhecida"))
        self.assertEqual(saida["superficie_sem_guia"], [])

    def test_remover_pagina_sem_guia_nao_e_superficie_nova(self):
        self.escrever("scripts/video/velha.html", "<p>velha</p>")
        self.gravar()
        self.git("tag", "-f", "antes")
        self.git("rm", "-q", "scripts/video/velha.html")
        saida = self.selecionar()
        self.assertEqual(self.nomes(saida, "cobertura_desconhecida"), ["scripts/video/velha.html"])

    def test_comando_removido_ainda_aponta_o_guia(self):
        self.git("rm", "-q", "scripts/video/revisar/uso.py")
        sem = CLI.replace('"revisar": revisar_uso, ', "").replace(
            "from scripts.video.revisar import uso as revisar_uso\n", ""
        )
        self.escrever("scripts/video/cli.py", sem)
        saida = self.selecionar()
        self.assertIn(("SKILL.md", "cita o comando revisar"), self.motivos(saida, "scripts/video/revisar/uso.py"))

    def test_caminho_externo_so_aparece_na_contagem(self):
        saida = self.mudar("scripts/outro.py")
        self.assertEqual(saida["caminhos_externos"], 4)
        texto = json.dumps(saida, ensure_ascii=False)
        for privado in ("NomePrivado", "TEXTO-PRIVADO", "/tmp/x", "fora.md", "corte.json"):
            self.assertNotIn(privado, texto)

    def test_atalho_de_guia_nao_e_seguido(self):
        fora = tempfile.TemporaryDirectory()
        self.addCleanup(fora.cleanup)
        alvo = Path(fora.name, "segredo.md")
        alvo.write_text("`interno.py`\n", encoding="utf-8")
        (self.raiz / GUIAS / "atalho.md").symlink_to(alvo)
        (self.raiz / GUIAS / "outro.md").symlink_to("../../../scripts/video/interno.py")
        saida = self.mudar("scripts/video/interno.py")
        self.assertEqual(self.nomes(saida, "cobertura_desconhecida"), ["scripts/video/interno.py"])

    def test_le_o_commit_e_nao_a_pasta_de_trabalho(self):
        self.mudar("scripts/video/interno.py")
        self.escrever(f"{GUIAS}/kit.md", "`interno.py`\n")
        saida = selecionar(self.raiz, "antes")
        self.assertEqual(self.nomes(saida, "cobertura_desconhecida"), ["scripts/video/interno.py"])

    def test_compara_do_ponto_em_que_a_branch_saiu(self):
        self.git("checkout", "-q", "-b", "ramo")
        self.mudar("scripts/video/interno.py")
        self.git("checkout", "-q", "main")
        self.mudar("scripts/video/portao.py")
        saida = selecionar(self.raiz, "main", "ramo")
        self.assertEqual(self.nomes(saida, "cobertura_desconhecida"), ["scripts/video/interno.py"])
        self.assertEqual(saida["superficie_sem_guia"], [])


class FalsosNegativos(Repositorio):
    def test_imports_diretos_de_fora_nao_sao_mudanca_alheia(self):
        imports = (
            "from scripts import pessoal\n"
            "from scripts.aprender import (atualizada as voz, caderno)\n"
            "import scripts.util as util\n"
            "from ..coletor.guarda import tranca\n"
        )
        self.escrever("scripts/video/interno.py", imports)
        self.escrever("scripts/video/test_exemplo.py", "import scripts.outro\n")
        usados = [
            "scripts/aprender/atualizada.py",
            "scripts/aprender/caderno.py",
            "scripts/coletor/guarda.py",
            "scripts/pessoal.py",
            "scripts/util.py",
        ]
        for caminho in usados:
            self.escrever(caminho, "raise RuntimeError\n")
        self.gravar()
        self.git("tag", "-f", "antes")
        saida = self.mudar(*usados, "scripts/outro.py")
        self.assertEqual(self.nomes(saida, "cobertura_desconhecida"), usados)
        self.assertEqual(self.nomes(saida, "nada"), ["scripts/outro.py"])
        self.assertEqual(saida["resultado"], "cobertura desconhecida")

    def test_imports_antes_e_depois_da_troca(self):
        self.escrever("scripts/video/interno.py", "from scripts import outro\n")
        self.gravar()
        self.git("tag", "-f", "antes")
        self.escrever("scripts/video/interno.py", "from scripts import novo\n")
        self.git("rm", "scripts/outro.py")
        saida = self.mudar("scripts/novo.py")
        self.assertEqual(
            self.nomes(saida, "cobertura_desconhecida"),
            ["scripts/novo.py", "scripts/outro.py", "scripts/video/interno.py"],
        )
        self.assertFalse(saida["nada"])

    def test_import_ilegivel_nao_diz_nada_nem_mostra_fonte(self):
        self.escrever("scripts/video/interno.py", "from scripts import (incompleto\n")
        self.gravar()
        self.git("tag", "-f", "antes")
        with self.assertRaises(Falha) as erro:
            self.mudar("scripts/outro.py")
        self.assertNotIn("incompleto", str(erro.exception))

    def test_guia_alterado_novo_e_removido_sem_citacao(self):
        removido = f"{GUIAS}/antigo.md"
        self.escrever(removido, "guia")
        self.gravar()
        self.git("tag", "-f", "antes")
        self.git("rm", removido)
        guias = [f"{GUIAS}/SKILL.md", removido, f"{GUIAS}/features/novo.md"]
        saida = self.mudar(guias[0], guias[2])
        self.assertEqual(self.nomes(saida, "conferir"), guias)
        for guia in guias:
            self.assertEqual(
                self.motivos(saida, guia), {(Path(guia).relative_to(GUIAS).as_posix(), "é o próprio guia"): []}
            )

    def test_guia_movido_para_fora_nao_some(self):
        self.git("mv", f"{GUIAS}/SKILL.md", "docs/fora.md")
        saida = self.selecionar()
        self.assertEqual(self.nomes(saida, "conferir"), ["docs/fora.md"])
        self.assertEqual(self.motivos(saida, "docs/fora.md"), {("SKILL.md", "é o próprio guia"): []})

    def test_mudar_guia_citado_preserva_a_citacao_e_o_motivo_proprio(self):
        guia = f"{GUIAS}/kit.md"
        saida = self.mudar(guia)
        self.assertEqual(
            self.motivos(saida, guia),
            {("SKILL.md", "cita o arquivo"): [4], ("kit.md", "é o próprio guia"): []},
        )

    def test_atalho_com_nome_de_fonte_nao_vira_dependencia(self):
        self.escrever("scripts/modelo.py", "import scripts.outro\n")
        (self.raiz / "scripts/video/atalho.py").symlink_to("../modelo.py")
        self.gravar()
        self.git("tag", "-f", "antes")
        self.assertEqual(self.mudar("scripts/outro.py")["resultado"], "nada a revisar")

    def test_comando_novo_em_modulo_existente_distingue_os_ja_citados(self):
        self.escrever(
            "scripts/video/cli.py", CLI.replace('{"revisar":', '{"extra": portao, "outra": portao, "revisar":')
        )
        self.escrever(f"{GUIAS}/kit.md", GUIA_KIT + "python -m scripts.video outra\n")
        saida = self.selecionar()
        self.assertEqual(
            saida["superficie_sem_guia"], [{"arquivo": "scripts/video/cli.py", "comandos_novos": ["extra"]}]
        )
        self.assertIn("extra", saida["nao_verificadas"])
        self.assertNotIn("outra", saida["nao_verificadas"])

    def test_comando_que_saiu_aponta_o_guia_que_ainda_o_cita(self):
        self.escrever("scripts/video/cli.py", CLI.replace('{"revisar": revisar_uso, ', "{"))
        saida = self.selecionar()
        self.assertEqual(
            self.motivos(saida, "scripts/video/cli.py"), {("SKILL.md", "cita o comando revisar, que saiu"): [3]}
        )

    def test_comando_removido_citado_solto_em_guia_de_feature_aponta_o_guia(self):
        guia = "features/pagina.md"
        self.escrever(f"{GUIAS}/{guia}", "`python -m scripts.video medir`\n`portao <mapa>` recusa sem página.\n")
        self.gravar()
        self.git("tag", "-f", "antes")
        self.escrever("scripts/video/cli.py", CLI.replace(', "portao": portao', ""))
        saida = self.selecionar()
        self.assertEqual(self.motivos(saida, "scripts/video/cli.py"), {(guia, "cita o comando portao, que saiu"): [2]})
        self.assertEqual(saida["cobertura_desconhecida"], [])

    def test_comando_removido_citado_no_indice_das_features_aponta_o_indice(self):
        indice = "features/README.md"
        self.escrever(f"{GUIAS}/{indice}", "| `cli` | [pagina.md](pagina.md) | `medir`, `portao` |\n")
        self.escrever(f"{GUIAS}/features/pagina.md", "`python -m scripts.video medir`\n")
        self.gravar()
        self.git("tag", "-f", "antes")
        self.escrever("scripts/video/cli.py", CLI.replace(', "portao": portao', ""))
        saida = self.selecionar()
        self.assertEqual(
            self.motivos(saida, "scripts/video/cli.py"), {(indice, "cita o comando portao, que saiu"): [1]}
        )


class Comando(Repositorio):
    def rodar(self, *args):
        saida, erro = io.StringIO(), io.StringIO()
        with redirect_stdout(saida), redirect_stderr(erro):
            codigo = main(["--raiz", str(self.raiz), "--base", "antes", *args])
        return codigo, saida.getvalue(), erro.getvalue()

    def test_imprime_json_e_sai_com_zero(self):
        self.mudar("scripts/video/interno.py")
        codigo, saida, erro = self.rodar()
        self.assertEqual((codigo, erro), (0, ""))
        self.assertEqual(json.loads(saida)["resultado"], "cobertura desconhecida")

    def test_sem_guia_nao_diz_nada_a_revisar(self):
        codigo, saida, erro = self.rodar("--guias", "NomePrivado")
        self.assertEqual((codigo, saida), (2, ""))
        self.assertIn("nenhum guia", erro)
        self.assertNotIn("NomePrivado", erro)

    def test_ref_invalida_nao_ecoa_o_que_foi_digitado(self):
        for args in (["--base", "NomePrivado"], ["--cabeca", "--output=x"], ["--raiz", "/nao/NomePrivado"]):
            with self.subTest(args):
                codigo, _, erro = self.rodar(*args) if args[0] != "--cabeca" else self.rodar("=".join(args))
                self.assertEqual(codigo, 2)
                self.assertNotIn("NomePrivado", erro)

    def test_cli_ausente_ou_ilegivel_recusa(self):
        for texto in (None, "DO_LACO = (", "X = 1\n"):
            with self.subTest(texto=texto):
                if texto is None:
                    self.git("rm", "-q", "scripts/video/cli.py")
                else:
                    self.escrever("scripts/video/cli.py", texto)
                self.gravar()
                with self.assertRaises(Falha):
                    selecionar(self.raiz, "antes")


if __name__ == "__main__":
    unittest.main()
