import unittest

from scripts.freios.cartao_da_pr import CAMPOS, LIMITE, faltas_do_cartao
from scripts.freios.registro_da_pr import conferir
from scripts.freios.test_registro_da_pr import pr

CARTAO = """## Para decidir

- **Muda:** o leitor para mesmo com um só relógio instalado.
- **Blast Radius:** o leitor pode continuar ligado.
- **Desfazer:** retire a alteração.
- **Provado:** simulação com um relógio.
- **Falta provar:** parada real.
- **Decisão:** só o merge, sem decisão de produto.
- **Recomendo:** esperar o encaixe.
- **Tela:** não muda
- **Door:** two-way
- **Atenção:** BAIXA

## Summary

Categoria: conserto
Sem issue
"""


class Cartao(unittest.TestCase):
    def test_so_a_partir_da_entrada_na_base(self):
        antiga = "Atenção: BAIXA\nCategoria: conserto\nSem issue"
        desde = "2026-01-01T00:00:00Z"
        for criada, corpo, vale in (
            ("2025-12-31T23:59:59Z", antiga, True),
            (desde, antiga, False),
            (desde, CARTAO, True),
        ):
            ok, motivo = conferir(pr(corpo, categoria="", criada=criada, cartao_desde=desde))
            self.assertEqual(ok, vale, motivo)

    def test_cada_campo_precisa_estar_visivel_e_preenchido(self):
        for campo in CAMPOS:
            linha = next(l for l in CARTAO.splitlines() if l.startswith(f"- **{campo}:"))
            for troca in ("", f"- **{campo}:**", f"<!--{linha}-->", "> " + linha, "    " + linha, linha + "\n" + linha):
                self.assertIn(campo, " ".join(faltas_do_cartao(CARTAO.replace(linha, troca))), troca)

    def test_no_topo_com_tamanho_limitado(self):
        self.assertTrue(faltas_do_cartao("## Summary\n" + CARTAO))
        tamanho = sum(len(l) for l in CARTAO.splitlines() if l.startswith("-"))
        no_limite = CARTAO.replace("leitor", "x" * (LIMITE - tamanho) + "leitor", 1)
        self.assertEqual(faltas_do_cartao(no_limite), [])
        self.assertIn("800", faltas_do_cartao(no_limite.replace("leitor", "xleitor", 1))[0])

    def test_porta_e_atencao_invalidas(self):
        self.assertIn("Door", faltas_do_cartao(CARTAO.replace("two-way", "talvez"))[0])
        self.assertIn("Atenção", faltas_do_cartao(CARTAO.replace("BAIXA", "pouca"))[0])

    def test_tela_pede_as_duas_imagens(self):
        tela = CARTAO.replace("não muda", "mostra aviso") + "\n## Evidence\n![antes](url)\n"
        self.assertIn("depois", faltas_do_cartao(tela)[0])
        self.assertEqual(faltas_do_cartao(tela + "![depois](url2)"), [])
