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


NO_CARTAO = f"- {CAMPO}"
COM_CARTAO = f"""## Para decidir

- **Muda:** o corpo da PR passa pela conferência.
- **Blast Radius:** quem publica à mão.
- **Desfazer:** reverter o merge.
- **Provado:** dados sintéticos.
- **Falta provar:** as listas de verdade.
- **Decisão:** só aprovar o merge, sem decisão de produto.
- **Recomendo:** aprovar.
- **Tela:** não muda
- **Door:** two-way
{NO_CARTAO}

## Summary

X

## Evidence

Y

## Merge Danger

**Categoria:** conserto

Sem issue

{TITULO}

Head: {HEAD}

Rodei o leitor com dados sintéticos e ele aceitou o corpo.
"""


class CorpoComCartao(unittest.TestCase):
    def test_isenta_o_campo_do_cartao_e_o_titulo_da_prova(self):
        linhas = COM_CARTAO.split("\n")
        esperado = {linhas.index(NO_CARTAO) + 1, linhas.index(TITULO) + 1}
        self.assertEqual(corpo_pr.metadados(COM_CARTAO, HEAD), esperado)

    def test_aceita_a_porta_sem_volta(self):
        sem_volta = COM_CARTAO.replace("two-way", "one-way")
        self.assertEqual(corpo_pr.metadados(sem_volta, HEAD), corpo_pr.metadados(COM_CARTAO, HEAD))

    def test_aceita_o_mesmo_valor_repetido_no_cartao(self):
        for linha in ("- **Door:** two-way", "- **Blast Radius:** quem publica à mão."):
            with self.subTest(linha=linha):
                corpo = COM_CARTAO.replace(linha, f"{linha}\n{linha}")
                self.assertTrue(corpo_pr.metadados(corpo, HEAD))

    def test_recusa_cartao_incoerente_e_diz_o_motivo(self):
        porta, alcance = "- **Door:** two-way", "- **Blast Radius:** quem publica à mão."
        for antes, depois, motivo in (
            (NO_CARTAO, CAMPO, "o cartão não tem a linha"),
            (NO_CARTAO, f"> {NO_CARTAO}", "o cartão não tem a linha"),
            (NO_CARTAO, f"```\n{NO_CARTAO}\n```", "o cartão não tem a linha"),
            (NO_CARTAO, NO_CARTAO.replace("ALTA", "BAIXA"), "o cartão não tem a linha"),
            (NO_CARTAO, f"{NO_CARTAO}\n- **Atenção:** BAIXA", 'linha "Atenção:".*mesmo valor'),
            ("Y\n", f"Y\n{CAMPO}\n", "outra linha de atenção"),
            ("Y\n", f"```\n{NO_CARTAO}\n```\n", "se repete"),
            ("Y\n", f"```\n{TITULO}\n```\n", "se repete"),
            (porta, "- **Door:** talvez", "Door: use two-way"),
            (porta, f"{porta}\n- **Door:** one-way", 'linha "Door:".*mesmo valor'),
            ("## Summary", "### Detalhe\n- **Door:** one-way\n## Summary", "linha Door.*mesmo valor"),
            (alcance, "- **Blast Radius:**", 'preencha a linha "Blast Radius:"'),
            (alcance, f"{alcance}\n- **Blast Radius:** outro", 'linha "Blast Radius:".*mesmo valor'),
            ("## Summary", "### Detalhe\n- **Blast Radius:** outro\n## Summary", "linha Blast Radius.*mesmo valor"),
            (
                "- **Muda:** o corpo da PR passa pela conferência.\n",
                "",
                'próximo título; preencha a linha "Muda:"',
            ),
            ("- **Tela:** não muda", "- **Tela:** botão novo", "tela alterada"),
            ("**Categoria:** conserto\n", "", "Merge Danger não traz"),
            ("Sem issue", "Closes #1", "falta Sem issue"),
            ("## Summary", f"## Para decidir\n{NO_CARTAO}\n## Summary", "os títulos"),
            ("Y\n", "Y\n# Outra parte\n", "os títulos"),
            ("Y\n", "Y\n### Para decidir\n", "se repete num subtítulo"),
        ):
            with self.subTest(depois=depois), self.assertRaisesRegex(corpo_pr.Invalido, motivo):
                corpo_pr.metadados(COM_CARTAO.replace(antes, depois, 1), HEAD)

    def test_o_limite_do_cartao_e_de_800_caracteres(self):
        inicio, fim = COM_CARTAO.index("- **Muda:**"), COM_CARTAO.index("\n\n## Summary")
        sobra = "a" * (800 - (fim - inicio))
        no_limite = COM_CARTAO.replace("conferência.", f"conferência.{sobra}")
        self.assertTrue(corpo_pr.metadados(no_limite, HEAD))
        with self.assertRaisesRegex(corpo_pr.Invalido, "até 800 caracteres"):
            corpo_pr.metadados(no_limite.replace("conferência.", "conferência.a"), HEAD)

    def test_campo_fora_do_cartao_nao_e_isento(self):
        movido = COM_CARTAO.replace(NO_CARTAO + "\n", "").replace("Y\n", f"Y\n{NO_CARTAO}\n")
        with self.assertRaisesRegex(corpo_pr.Invalido, "o cartão não tem a linha"):
            corpo_pr.metadados(movido, HEAD)


class CorpoDaPR(unittest.TestCase):
    def test_numero_exato_sem_promover_prova_parcial(self):
        self.assertEqual(corpo_pr.metadados(CORPO, HEAD), {8, 11})
        self.assertIsNotNone(registro_da_pr.falta_da_prova(CORPO, HEAD))
        self.assertEqual(corpo_pr.metadados(CORPO.replace(TITULO, f"{TITULO}\n"), HEAD), {8, 11})
        completo = CORPO.replace("BLOQUEADA-parcial", registro_da_pr.FRASE)
        self.assertEqual(corpo_pr.metadados(completo, HEAD), {8, 11})

    def test_aceita_toda_prova_que_o_check_da_pr_aceita(self):
        inicio = CORPO.split(TITULO)[0]
        nota = "Rodei o leitor com dados sintéticos e ele aceitou o corpo."
        depois = f"Provado agora: {nota}\nPrimeiro caso real: a próxima PR\nComo desfazer: reverter o merge"
        for prova in (nota, f"{registro_da_pr.FRASE}\n{nota}", f"{registro_da_pr.PROVA_DEPOIS}\n{depois}"):
            corpo = f"{inicio}{TITULO}\n\nHead: {HEAD}\n\n{prova}\n"
            with self.subTest(prova=prova):
                self.assertIsNone(registro_da_pr.falta_da_prova(corpo, HEAD))
                self.assertEqual(corpo_pr.metadados(corpo, HEAD), {8, 11})

    def test_recusa_prova_que_nao_vale_e_diz_o_motivo(self):
        inicio = CORPO.split(TITULO)[0]
        for prova, motivo in (
            (f"Head: {HEAD}\ncurta", "não explica"),
            (f"Head: {HEAD}\n{registro_da_pr.PROVA_DEPOIS}\nProvado agora: x", "Como desfazer"),
            (f"Head: {HEAD}\nO leitor rodou.\nNÃO COBERTO: o caso real", "prova parcial"),
            (f"BLOQUEADA-parcial\nHead: {'b' * 40}\nfalta o caso real", "não é o head"),
        ):
            with self.subTest(prova=prova), self.assertRaisesRegex(corpo_pr.Invalido, motivo):
                corpo_pr.metadados(f"{inicio}{TITULO}\n{prova}\n", HEAD)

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

    def test_aceita_o_que_o_modelo_da_pr_deixa_escrever(self):
        issue = "Closes https://github.com/itsfromvinicius/home-repo/issues/"
        for antes, depois in (
            ("X\n", "```text\nantes -> depois\n```\n"),
            ("one-way\n", "one-way\n\nNão se `desfaz` depois.\n\n"),
            ("revisão\n", "revisão\n\nQuem usa o modo sente.\n\n"),
            ("Sem issue", f"{issue}1\n{issue}2"),
        ):
            corpo = CORPO.replace(antes, depois)
            linhas = corpo.split("\n")
            with self.subTest(depois=depois):
                esperado = {linhas.index(CAMPO) + 1, linhas.index(TITULO) + 1}
                self.assertEqual(corpo_pr.metadados(corpo, HEAD), esperado)

    def test_campos_do_risco_repetidos_ou_fora_da_ordem(self):
        for antes, depois in (
            ("X\n", "<!-- X -->\n"),
            ("**Door:** one-way", "**Door:** one-way\n**Door:** two-way"),
            ("**Door:** one-way", "**Door:** talvez"),
            ("**Blast Radius:** revisão", "**Blast Radius:** ."),
            ("**Door:** one-way\n**Blast Radius:** revisão", "**Blast Radius:** revisão\n**Door:** one-way"),
            (f"{CAMPO}\n**Categoria:** conserto\nSem issue", f"Sem issue\n{CAMPO}\n**Categoria:** conserto"),
            ("Sem issue", "Closes #1"),
            ("**Categoria:** conserto\n", ""),
            ("Y\n", f"```\n{CAMPO}\n```\n"),
            ("Y\n", f"```\n{TITULO}\n```\n"),
        ):
            with self.subTest(depois=depois), self.assertRaises(corpo_pr.Invalido):
                corpo_pr.metadados(CORPO.replace(antes, depois), HEAD)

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
            HEAD,
        ):
            with self.subTest(valor=valor), self.assertRaises(corpo_pr.Invalido):
                corpo_pr.metadados(CORPO.replace(valor, ""), HEAD)
        with self.assertRaises(corpo_pr.Invalido):
            corpo_pr.metadados(CORPO, "b" * 40)
