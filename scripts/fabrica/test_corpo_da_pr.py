import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from scripts.fabrica import conserto, entrega, travas
from scripts.freios.registro_da_pr import faltas_do_cartao

HEAD = "4a2529269040801f7e8553902ecb767a3793f2bd"
CARTAO = """## Para decidir

- **Muda:** o aviso sai uma vez.
- **Blast Radius:** se falhar, o dono vê aviso repetido.
- **Desfazer:** reverter o merge.
- **Provado:** teste falhou antes e passa.
- **Falta provar:** nada
- **Decisão:** só aprovar o merge, sem decisão de produto.
- **Recomendo:** aprovar; correção pequena.
- **Tela:** não muda
- **Door:** two-way
- **Atenção:** ALTA"""
DECIDI = "Decidi manter o formato porque é o mais fácil de desfazer; para desfazer, reverter o merge."
TRAVA = "- Trava: aperta: o corpo com texto fora do lugar é arrumado."
ENTREGA = f"Entrega: integral {HEAD}"
RESTO = "Pedido: o aviso.\n\n## Evidence\n\nteste\n"
DA_PR_1517 = f"{CARTAO}\n\n{DECIDI}\n\n{TRAVA}\n\n## Summary\n{ENTREGA}\n\n{RESTO}"


def rodar(passo, corpo, *args):
    with tempfile.TemporaryDirectory() as pasta:
        arquivo = Path(pasta) / "corpo.md"
        arquivo.write_text(corpo, encoding="utf-8")
        with redirect_stdout(io.StringIO()) as saida:
            codigo = entrega.main([passo, str(arquivo), *args])
        return codigo, saida.getvalue(), arquivo.read_text(encoding="utf-8")


def completar(corpo):
    codigo, saida, novo = rodar("completar", corpo, HEAD)
    assert codigo == 0, saida
    return saida.strip(), novo


def arrumado(corpo):
    return rodar("conferir", corpo)[2]


def depois_do_titulo(corpo):
    return [linha for linha in corpo.split("## Summary", 1)[1].splitlines() if linha]


class TextoForaDoLugar(unittest.TestCase):
    def test_corpo_como_o_da_1517_fica_valido_sem_perder_texto(self):
        self.assertTrue(faltas_do_cartao(DA_PR_1517))
        link, novo = completar(DA_PR_1517)
        self.assertEqual([], faltas_do_cartao(novo))
        self.assertEqual("Closes", link)
        self.assertEqual([ENTREGA, DECIDI, TRAVA], depois_do_titulo(novo)[:3])
        self.assertTrue(set(DA_PR_1517.splitlines()) <= set(novo.splitlines()))
        self.assertEqual(["aperta: o corpo com texto fora do lugar é arrumado."], conserto.MUDANCA.findall(novo))
        self.assertTrue(travas.o_que_muda({"registros": [], "corpo": novo}).startswith("aperta: "))
        self.assertEqual(novo, completar(novo)[1])

    def test_explicacao_da_entrega_parcial_fica_junto_dela(self):
        parcial = "Entrega: parcial\nFalta a execução real."
        novo = completar(DA_PR_1517.replace(ENTREGA, parcial))[1]
        self.assertEqual([*parcial.splitlines(), DECIDI], depois_do_titulo(novo)[:3])

    def test_entrega_escrita_acima_do_titulo_vira_a_primeira_depois_dele(self):
        corpo = f"{CARTAO}\n\n{DECIDI}\n{ENTREGA}\n\n## Summary\n\n{RESTO}"
        link, novo = completar(corpo)
        self.assertEqual("Closes", link)
        self.assertEqual([ENTREGA, DECIDI], depois_do_titulo(novo)[:2])
        self.assertEqual([], faltas_do_cartao(novo))

    def test_sem_entrega_o_texto_vem_logo_abaixo_do_titulo(self):
        novo = completar(DA_PR_1517.replace(ENTREGA, ""))[1]
        self.assertEqual([DECIDI, TRAVA, "Pedido: o aviso."], depois_do_titulo(novo)[:3])

    def test_outra_secao_antes_do_titulo_nao_e_levada(self):
        corpo = DA_PR_1517.replace("## Summary", "## Prova real\n\nrodei\n\n## Summary")
        novo = completar(corpo)[1]
        self.assertEqual([], faltas_do_cartao(novo))
        self.assertLess(novo.index("## Prova real"), novo.index("## Summary"))
        self.assertEqual([ENTREGA, DECIDI, TRAVA], depois_do_titulo(novo)[:3])

    def test_texto_colado_no_cartao_sai_exato(self):
        corpo = f"{CARTAO}\n{DECIDI}\n## Summary\n{ENTREGA}"
        self.assertEqual(f"{CARTAO}\n\n## Summary\n{ENTREGA}\n\n{DECIDI}\n", arrumado(corpo))

    def test_sem_entrega_o_texto_fica_colado_no_titulo(self):
        corpo = f"{CARTAO}\n\n{DECIDI}\n\n## Summary\n\nPedido: o aviso."
        self.assertEqual(f"{CARTAO}\n\n## Summary\n{DECIDI}\n\nPedido: o aviso.\n", arrumado(corpo))

    def test_titulo_de_outro_nivel_nao_serve_de_destino_nem_de_cartao(self):
        for antes, depois in (
            ("## Summary", "# Summary"),
            ("## Summary", "### Summary"),
            ("## Para decidir", "# Para decidir"),
            ("## Para decidir", "### Para decidir"),
            ("## Para decidir", "## Resumo"),
        ):
            with self.subTest(depois=depois):
                corpo = DA_PR_1517.replace(antes, depois)
                self.assertEqual(corpo, arrumado(corpo))

    def test_titulo_principal_encerra_o_texto_solto(self):
        novo = arrumado(DA_PR_1517.replace("## Summary", "# Anexo\n\nnota\n\n## Summary"))
        self.assertLess(novo.index("# Anexo"), novo.index("## Summary"))
        self.assertEqual([ENTREGA, DECIDI, TRAVA], depois_do_titulo(novo)[:3])

    def test_entrega_de_exemplo_no_texto_solto_nao_vira_declaracao(self):
        for abre, fecha in (("```", "```"), ("<!--", "-->")):
            with self.subTest(abre=abre):
                exemplo = [abre, ENTREGA, fecha]
                solto = "\n".join(exemplo)
                link, novo = completar(f"{CARTAO}\n\n{solto}\n\n{TRAVA}\n\n## Summary\n\n{RESTO}")
                self.assertEqual("Refs", link)
                self.assertEqual([*exemplo, TRAVA], depois_do_titulo(novo)[:4])

    def test_texto_movido_nao_entra_em_bloco_colado_na_entrega(self):
        for bloco in ("```\na\n\nb\n```", "<!-- a\n\nb -->", "### Detalhe\na"):
            with self.subTest(bloco=bloco):
                novo = completar(DA_PR_1517.replace(ENTREGA, f"{ENTREGA}\n{bloco}"))[1]
                self.assertIn(bloco, novo)
                self.assertEqual([ENTREGA, DECIDI, TRAVA], depois_do_titulo(novo)[:3])
                self.assertTrue(travas.o_que_muda({"registros": [], "corpo": novo}).startswith("aperta: "))

    def test_titulo_no_meio_do_cartao_fica_como_esta(self):
        corpo = DA_PR_1517.replace("- **Door:**", "## Summary\n- **Door:**")
        self.assertEqual(corpo, arrumado(corpo))

    def test_cartao_incompleto_ou_sem_titulo_fica_como_esta(self):
        for antes, depois in (("- **Door:** two-way\n", ""), ("## Summary", "## Resumo")):
            with self.subTest(antes=antes):
                corpo = DA_PR_1517.replace(antes, depois)
                self.assertTrue(completar(corpo)[1].startswith(corpo.rstrip()))


class FaltaDitaAoAgente(unittest.TestCase):
    def test_conferir_arruma_o_lugar_e_aprova(self):
        codigo, saida, novo = rodar("conferir", DA_PR_1517)
        self.assertEqual((0, ""), (codigo, saida))
        self.assertEqual([], faltas_do_cartao(novo))

    def test_conferir_diz_o_que_o_codigo_nao_conserta(self):
        longo = DA_PR_1517.replace("o aviso sai uma vez.", "x" * 900).replace("- **Atenção:** ALTA\n", "")
        codigo, saida, novo = rodar("conferir", longo)
        self.assertEqual(1, codigo)
        for falta in ("encurte o cartão", 'preencha a linha "Atenção:"'):
            self.assertIn(falta, saida)
        self.assertNotIn("**Categoria:**", novo)


if __name__ == "__main__":
    unittest.main()
