import unittest
from unittest.mock import patch

from scripts.freios import links
from scripts.freios.apoio_de_teste import contexto_de_memoria


class TesteDosLinks(unittest.TestCase):
    def verificar(self, arquivos, link_simbolico=None, excecoes=None):
        return links.verificar(contexto_de_memoria(arquivos, links=link_simbolico, excecoes=excecoes))

    def test_link_para_arquivo_existente_passa(self):
        arquivos = {"README.md": "[guia](docs/guia.md)\n", "docs/guia.md": "oi\n"}
        self.assertEqual(self.verificar(arquivos), [])

    def test_link_quebrado_falha_com_arquivo_e_linha(self):
        achados = self.verificar({"README.md": "oi\n\n[guia](docs/guia.md)\n"})
        self.assertEqual([(a.arquivo, a.linha) for a in achados], [("README.md", 3)])

    def test_caminho_e_relativo_a_pasta_do_arquivo(self):
        arquivos = {"wiki/a.md": "[b](b.md) [c](../c.md) [d](../d.md)\n", "wiki/b.md": "", "c.md": ""}
        achados = self.verificar(arquivos)
        self.assertEqual([a.detalhe.split()[2] for a in achados], ["../d.md"])

    def test_ancora_consulta_e_destino_com_ancora_so_contam_o_arquivo(self):
        arquivos = {"a.md": "[x](b.md#secao) [y](b.md?v=1) [z](#aqui)\n", "b.md": ""}
        self.assertEqual(self.verificar(arquivos), [])

    def test_endereco_externo_e_email_ficam_fora(self):
        texto = "[a](https://x.com/a) [b](mailto:a@example.com) [c](C:/nada) [d](/absoluto)\n"
        self.assertEqual(self.verificar({"a.md": texto}), [])

    def test_link_dentro_de_codigo_fica_fora(self):
        texto = "`[a](nada.md)`\n\n```\n[b](nada.md)\n```\n\n~~~md\n[c](nada.md)\n~~~\n"
        self.assertEqual(self.verificar({"a.md": texto}), [])

    def test_exemplo_da_1072_nao_exige_as_skills(self):
        texto = "> ```\n> `./a/SKILL.md`\n> ```\n\n    `./b/SKILL.md`\n"
        self.assertEqual(self.verificar({"a.md": texto}), [])

    def test_codigo_na_lista_ou_citacao_nao_esconde_a_prosa_seguinte(self):
        for bloco in (
            "- ```\n  [x](nada.md)\n  ```",
            "> > ~~~\n> > [x](nada.md)\n> > ~~~",
            "- item\n\n      [x](nada.md)",
        ):
            with self.subTest(bloco=bloco):
                texto = bloco + "\n[y](falta.md) `./b/SKILL.md`"
                self.assertEqual([a.linha for a in self.verificar({"a.md": texto})], [4, 4])

    def test_recuo_de_continuacao_nao_e_codigo(self):
        for inicio in ("prosa\n", "- item\n\n", "10. item\n\n", "> prosa\n"):
            with self.subTest(inicio=inicio):
                texto = inicio + "    [x](nada.md) `./b/SKILL.md`"
                self.assertEqual(len(self.verificar({"a.md": texto})), 2)

    def test_sem_leitura_segura_cobra_ate_os_exemplos(self):
        texto = "```\n[x](nada.md) `./a/SKILL.md`\n```"
        with patch.dict("sys.modules", markdown_it=None):
            self.assertEqual([a.linha for a in self.verificar({"a.md": texto})], [2, 2])
        with patch("markdown_it.MarkdownIt.parse", side_effect=ValueError):
            self.assertEqual([a.linha for a in self.verificar({"a.md": texto})], [2, 2])

    def test_separador_unicode_nao_desloca_a_cerca_sobre_um_link(self):
        texto = "ab\u2028cd\n[x](real.md)\n```\nabc\n```"
        self.assertEqual([a.linha for a in self.verificar({"a.md": texto})], [3])

    def test_texto_depois_do_bloco_de_codigo_volta_a_valer(self):
        texto = "```\n[b](nada.md)\n```\n[c](falta.md)\n"
        achados = self.verificar({"a.md": texto})
        self.assertEqual([a.linha for a in achados], [4])

    def test_link_para_pasta_existente_passa(self):
        arquivos = {"a.md": "[p](pasta/)\n", "pasta/x.md": ""}
        self.assertEqual(self.verificar(arquivos), [])

    def test_link_de_referencia_e_imagem(self):
        texto = "![img](fig.png)\n\n[ref]: outro.md\n[ext]: https://x.com\n"
        achados = self.verificar({"a.md": texto})
        self.assertEqual(sorted(a.detalhe.split()[2] for a in achados), ["fig.png", "outro.md"])

    def test_link_com_espaco_codificado(self):
        arquivos = {"a.md": "[x](meu%20arquivo.md)\n", "meu arquivo.md": ""}
        self.assertEqual(self.verificar(arquivos), [])

    def test_caminho_que_passa_por_link_simbolico_vale(self):
        arquivos = {"a.md": "[x](.claude/skills/ola/SKILL.md)\n", ".agents/skills/ola/SKILL.md": ""}
        self.assertEqual(self.verificar(arquivos, {".claude/skills/ola": "../../.agents/skills/ola"}), [])

    def test_skill_da_raiz_e_relativo_ao_documento_com_linha_e_caminho(self):
        origem = "docs/guia.md"
        texto = "Leia `.agents/skills/a/SKILL.md` e `./b/SKILL.md`.\n\nUse `` ../c/SKILL.md ``."
        achados = self.verificar({origem: texto})
        self.assertEqual([(a.arquivo, a.linha) for a in achados], [(origem, 1), (origem, 1), (origem, 3)])
        for achado, citado in zip(achados, [".agents/skills/a", "./b", "../c"], strict=True):
            self.assertIn(citado + "/SKILL.md", achado.detalhe)
        validos = {".agents/skills/a/SKILL.md": "", "docs/b/SKILL.md": "", "c/SKILL.md": ""}
        self.assertEqual(self.verificar({origem: texto, **validos}), [])

    def test_skill_pelo_atalho_do_indice(self):
        arquivos = {"docs/a.md": "`.claude/skills/demo/SKILL.md`", ".agents/skills/demo/SKILL.md": ""}
        atalho = ".claude/skills/demo"
        self.assertEqual(self.verificar(arquivos, {atalho: "../../.agents/skills/demo"}), [])
        for alvo in ("../../ausente", "../../../fora", "/externo", "demo"):
            with self.subTest(alvo=alvo):
                self.assertEqual(len(self.verificar(arquivos, {atalho: alvo})), 1)

    def test_skill_precisa_ser_arquivo_do_indice(self):
        arquivos = {"a.md": "`./a/SKILL.md`", "original.md": ""}
        alvo = "a/SKILL.md"
        self.assertEqual(self.verificar(arquivos, {alvo: "../original.md"}), [])
        self.assertEqual(len(self.verificar(arquivos, {alvo: "/externo/SKILL.md"})), 1)
        self.assertEqual(len(self.verificar({**arquivos, alvo + "/outro": ""})), 1)

    def test_exemplos_parametros_e_caminhos_externos_nao_sao_citacoes(self):
        exemplos = [
            ".agents/skills/<nome>/SKILL.md",
            ".claude/skills/*/SKILL.md",
            "./{nome}/SKILL.md",
            "../$NOME/SKILL.md",
            "./a/SKILL.md?x=1",
            "./a/SKILL.md#b",
            "../../fora/SKILL.md",
            "/tmp/a/SKILL.md",
            "~/a/SKILL.md",
            "https://example.com/a/SKILL.md",
            "SKILL.md",
            "demo/SKILL.md",
            "./a/OUTRO-SKILL.md",
            "cat ./a/SKILL.md",
        ]
        texto = " ".join(f"`{exemplo}`" for exemplo in exemplos)
        self.assertEqual(self.verificar({"docs/a.md": texto}), [])

    def test_crases_internas_escapadas_ou_desiguais_nao_formam_citacao(self):
        for exemplo in ("``exemplo `./a/SKILL.md` aqui``", r"\`./a/SKILL.md\`", "``./a/SKILL.md`", "`./a/SKILL.md``"):
            with self.subTest(exemplo=exemplo):
                self.assertEqual(self.verificar({"a.md": exemplo}), [])

    def test_tres_crases_na_mesma_linha_nao_abrem_bloco(self):
        texto = "```./a/SKILL.md```\n\n`./b/SKILL.md`\n"
        self.assertEqual([a.linha for a in self.verificar({"a.md": texto})], [1, 3])

    def test_exemplos_cercados_nao_contam_e_a_linha_depois_se_mantem(self):
        for cerca in ("```", "~~~", "````"):
            texto = f"{cerca}md\n`./a/SKILL.md`\n{cerca}\n`./b/SKILL.md`"
            self.assertEqual([a.linha for a in self.verificar({"a.md": texto})], [4])

    def test_arquivos_que_nao_sao_md_ficam_fora(self):
        self.assertEqual(self.verificar({"a.txt": "[x](nada.md)\n"}), [])

    def test_excecao_com_motivo_libera_o_arquivo(self):
        excecoes = {"links": [{"glob": "modelos/", "motivo": "modelo com links de exemplo"}]}
        self.assertEqual(self.verificar({"modelos/a.md": "[x](nada.md)\n"}, excecoes=excecoes), [])


if __name__ == "__main__":
    unittest.main()
