import unittest

from scripts.aprender import corpo_pr
from scripts.freios import registro_da_pr

HEAD = "a" * 40
CAMPO = "**Atenção:** " + "ALTA"
TITULO = f"## {registro_da_pr.SECAO_DA_PROVA}"
CORPO = f"""## Summary
X
## Evidence
Y
## Merge Danger
**Door:** one-way
**Blast Radius:** revisão
{CAMPO}
**Categoria:** conserto
Sem issue
## {registro_da_pr.SECAO_DA_PROVA}
BLOQUEADA-parcial
Head: {HEAD}
Só dados sintéticos; faltam as verificações externas.
"""


class CorpoDaPR(unittest.TestCase):
    def test_numero_exato_sem_promover_prova_parcial(self):
        self.assertEqual(corpo_pr.metadados(CORPO, HEAD), {8, 11})
        self.assertIsNotNone(registro_da_pr.falta_da_prova(CORPO, HEAD))
        completo = CORPO.replace("BLOQUEADA-parcial", registro_da_pr.FRASE)
        self.assertEqual(corpo_pr.metadados(completo, HEAD), {8, 11})

    def test_campo_fora_da_secao(self):
        sem = CORPO.replace(CAMPO, "")
        for destino in ("X", "Y", "BLOQUEADA-parcial"):
            with self.subTest(destino=destino), self.assertRaises(corpo_pr.Invalido):
                corpo_pr.metadados(sem.replace(destino, destino + "\n" + CAMPO), HEAD)

    def test_linha_exata_e_unica(self):
        for linha in (
            CAMPO.lower(),
            CAMPO + "!",
            CAMPO + " ",
            "> " + CAMPO,
            "    " + CAMPO,
            f"<!--\n{CAMPO}\n-->",
            f"```\n{CAMPO}\n```",
            f"{CAMPO}\n{CAMPO}",
            CAMPO + "\nAtenção: BAIXA",
            CAMPO + " texto",
            CAMPO.replace("*", ""),
        ):
            with self.subTest(linha=linha), self.assertRaises(corpo_pr.Invalido):
                corpo_pr.metadados(CORPO.replace(CAMPO, linha), HEAD)

    def test_subtitulo_nao_pode_se_passar_pela_secao_obrigatoria(self):
        inicio, resto = CORPO.split("## Merge Danger\n")
        campos, prova = resto.split(TITULO)
        for falso in ("### Merge Danger", "#### merge danger", "### **Merge Danger**"):
            movido = inicio.replace("X", f"X\n{falso}\n{campos}")
            with self.subTest(falso=falso), self.assertRaises(corpo_pr.Invalido):
                corpo_pr.metadados(f"{movido}## Merge Danger\nZ\n{TITULO}{prova}", HEAD)

    def test_titulo_e_campo_so_no_lugar_exato(self):
        for literal in (TITULO, CAMPO):
            for variante in (
                literal + " extra",
                "- " + literal,
                "1. " + literal,
                literal + "\n" + literal,
                f"> {literal}",
                f"```\n{literal}\n```",
                f"<!--\n{literal}\n-->",
                "    " + literal,
            ):
                with self.subTest(variante=variante), self.assertRaises(corpo_pr.Invalido):
                    corpo_pr.metadados(CORPO.replace(literal, variante), HEAD)
        for anterior in ("Sem issue", "**Blast Radius:** revisão"):
            literal = TITULO if anterior == "Sem issue" else CAMPO
            trocado = CORPO.replace(f"{anterior}\n{literal}", f"{literal}\n{anterior}")
            with self.assertRaises(corpo_pr.Invalido):
                corpo_pr.metadados(trocado, HEAD)

    def test_corpo_incompleto_ou_incoerente(self):
        for valor in (
            "## Summary",
            "## Evidence",
            "## Merge Danger",
            f"## {registro_da_pr.SECAO_DA_PROVA}",
            "one-way",
            "**Blast Radius:**",
            "conserto",
            "Sem issue",
            "BLOQUEADA-parcial",
            HEAD,
        ):
            with self.subTest(valor=valor), self.assertRaises(corpo_pr.Invalido):
                corpo_pr.metadados(CORPO.replace(valor, ""), HEAD)
        with self.assertRaises(corpo_pr.Invalido):
            corpo_pr.metadados(CORPO, "b" * 40)
