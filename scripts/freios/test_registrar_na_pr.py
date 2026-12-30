import contextlib
import io
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from scripts.freios import registrar_na_pr
from scripts.freios.registro_da_pr import SECAO_DA_PROVA, SEM_ISSUE, Pr, conferir
from scripts.freios.registrar_na_pr import corpo_com_a_prova, ler_argumentos, secao_da_prova
from scripts.freios.test_cartao_da_pr import CARTAO
from scripts.freios.test_registro_da_pr import CATEGORIA, FECHA, HEAD, OUTRO, REPO, prova, revisao

CORPO = f"Atenção: BAIXA\n{CATEGORIA}\n\n{FECHA}\n"


class ClienteFalso:
    def __init__(self, corpo=CORPO, registros=(), arquivos=("wiki/index.md",), head=HEAD):
        self.repositorio = REPO
        self.corpo = corpo
        self.registros = list(registros)
        self.arquivos = [{"filename": a} for a in arquivos]
        self.head = head
        self.escritas = []
        self.leituras = []
        self.issue = {"number": 12}

    def pedir(self, metodo, caminho, corpo=None):
        if metodo != "GET":
            self.escritas.append((metodo, caminho, corpo))
            return None
        self.leituras.append(caminho)
        if caminho.startswith("issues/"):
            return self.issue
        return {"body": self.corpo, "head": {"sha": self.head}, "user": {"login": "dono"}}

    def todas(self, caminho):
        if caminho.endswith("/comments"):
            return [{"body": r, "author_association": "OWNER", "created_at": "2026"} for r in self.registros]
        return self.arquivos if caminho.endswith("/files") else []


def rodar(cliente, *argv, nota=None, achados="[]"):
    saida = io.StringIO()
    with tempfile.TemporaryDirectory() as pasta, contextlib.redirect_stdout(saida):
        arquivo = Path(pasta, "achados.json")
        arquivo.write_text(achados, encoding="utf-8")
        extra = ["--achados", str(arquivo)] if argv[0] == "revisao" else []
        args = ler_argumentos([*argv, *extra, "--pr", "7"])
        codigo = registrar_na_pr.executar(cliente, args, nota or "")
    return codigo, saida.getvalue()


REVISAO_ARGS = ("revisao", "--head", HEAD, "--autor", "agente-a", "--revisor", "agente-b", "--risco", "baixa")


class Revisao(unittest.TestCase):
    def test_ensaio_nao_escreve_e_mostra_o_que_o_check_diria(self):
        cliente = ClienteFalso()
        codigo, saida = rodar(cliente, *REVISAO_ARGS)
        self.assertEqual(codigo, 0, saida)
        self.assertEqual(cliente.escritas, [])
        self.assertIn("ensaio", saida)
        self.assertIn(f"Head: {HEAD}", saida)
        self.assertIn("registro da PR ok", saida)

    def test_sim_exige_comando_local_e_fica_dentro_da_revisao(self):
        args = (*REVISAO_ARGS, "--publicar", "--exige-pessoa", "sim", "--sim-do-dono")
        cliente = ClienteFalso()
        with patch.dict("os.environ", GITHUB_ACTIONS="true"):
            self.assertEqual(rodar(cliente, *args, "autorizo")[0], 1)
        with patch.dict("os.environ", GITHUB_ACTIONS=""):
            self.assertEqual(rodar(cliente, *args, "sim\nHead: outro")[0], 1)
            self.assertFalse(cliente.escritas)
            rodar(cliente, *args, "pode entrar")
        self.assertIn("Exige pessoa: sim\nSim do dono: pode entrar\nAchados:", cliente.escritas[0][2]["body"])

    def test_publicar_envia_uma_revisao_do_tipo_comentario_no_head(self):
        cliente = ClienteFalso()
        codigo, saida = rodar(cliente, *REVISAO_ARGS, "--publicar")
        self.assertEqual(codigo, 0, saida)
        ((metodo, caminho, corpo),) = cliente.escritas
        self.assertEqual((metodo, caminho), ("POST", "pulls/7/reviews"))
        self.assertEqual((corpo["event"], corpo["commit_id"]), ("COMMENT", HEAD))
        self.assertIn("Veredito: CLEAN", corpo["body"])

    def test_registro_publicado_passa_no_conferir_do_check(self):
        cliente = ClienteFalso()
        rodar(cliente, *REVISAO_ARGS, "--publicar")
        corpo = cliente.escritas[0][2]["body"]
        ok, mensagem = conferir_com(corpo)
        self.assertTrue(ok, mensagem)

    def test_nota_entra_depois_das_linhas_do_registro(self):
        cliente = ClienteFalso()
        _, saida = rodar(cliente, *REVISAO_ARGS, nota="Achei tudo em ordem.\n")
        self.assertIn("Achei tudo em ordem.", saida)

    def test_achado_de_5_publica_findings_sem_abrir_issue(self):
        cliente = ClienteFalso()
        achado = '[{"arquivo": "a.py", "linha": 1, "oque": "quebra", "repeticao": 5, "perigo": 1, "prova": "rodei"}]'
        codigo, saida = rodar(cliente, *REVISAO_ARGS, "--publicar", achados=achado)
        self.assertEqual(codigo, 1, saida)
        ((_, _, corpo),) = cliente.escritas
        self.assertIn("Veredito: FINDINGS", corpo["body"])
        self.assertIn("Nota: 5", corpo["body"])

    def test_achado_sem_prova_nada_publica(self):
        cliente = ClienteFalso()
        achado = '[{"arquivo": "a.py", "linha": 1, "oque": "quebra", "repeticao": 5, "perigo": 1}]'
        codigo, saida = rodar(cliente, *REVISAO_ARGS, "--publicar", achados=achado)
        self.assertEqual((codigo, cliente.escritas), (1, []), saida)
        self.assertIn("faltam os campos prova", saida)

    def test_veredito_nao_e_opcao(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            ler_argumentos(["revisao", "--pr", "7", "--veredito", "CLEAN"])

    def test_recusa_head_que_nao_e_o_da_pr(self):
        cliente = ClienteFalso()
        args = list(REVISAO_ARGS)
        args[2] = OUTRO
        codigo, saida = rodar(cliente, *args, "--publicar")
        self.assertEqual(codigo, 1)
        self.assertIn("o head da PR agora é", saida)
        self.assertEqual(cliente.escritas, [])

    def test_recusa_head_abreviado(self):
        args = list(REVISAO_ARGS)
        args[2] = HEAD[:8]
        codigo, saida = rodar(ClienteFalso(), *args)
        self.assertEqual(codigo, 1)
        self.assertIn("SHA inteiro", saida)

    def test_recusa_revisor_igual_ao_autor(self):
        args = list(REVISAO_ARGS)
        args[6] = "agente-a"
        cliente = ClienteFalso()
        codigo, saida = rodar(cliente, *args, "--publicar")
        self.assertEqual(codigo, 1)
        self.assertIn("próprio autor", saida)
        self.assertEqual(cliente.escritas, [])

    def test_recusa_quem_abriu_a_pr_como_revisor(self):
        args = list(REVISAO_ARGS)
        args[6] = "dono"
        codigo, saida = rodar(ClienteFalso(), *args)
        self.assertEqual(codigo, 1)
        self.assertIn("quem abriu a PR", saida)

    def test_pede_as_opcoes_que_faltam(self):
        codigo, saida = rodar(ClienteFalso(), "revisao", "--head", HEAD)
        self.assertEqual(codigo, 1)
        self.assertIn("--autor, --revisor, --risco", saida)

    def test_risco_invalido(self):
        args = list(REVISAO_ARGS)
        args[-1] = "enorme"
        codigo, saida = rodar(ClienteFalso(), *args)
        self.assertEqual(codigo, 1)
        self.assertIn("baixa, media ou alta", saida)


def conferir_com(registro):
    return conferir(Pr(corpo=CORPO, head=HEAD, registros=[registro], autor="dono", repositorio=REPO))


class Prova(unittest.TestCase):
    ALTA = f"Atenção: ALTA\n{CATEGORIA}\n\n{FECHA}\n"
    NOTA = "Rodei o workflow numa PR de teste e o check apareceu verde no head.\n"

    def test_publicar_troca_o_corpo_com_a_secao_e_o_head(self):
        cliente = ClienteFalso(corpo=self.ALTA, registros=[revisao(HEAD)])
        codigo, saida = rodar(cliente, "prova", "--head", HEAD, "--cobertura", "total", "--publicar", nota=self.NOTA)
        self.assertEqual(codigo, 0, saida)
        ((metodo, caminho, corpo),) = cliente.escritas
        self.assertEqual((metodo, caminho), ("PATCH", "pulls/7"))
        self.assertIn(f"PROVADO 100% REAL\nHead: {HEAD}", corpo["body"])
        self.assertTrue(corpo["body"].startswith(self.ALTA.rstrip()))

    def test_total_sem_nota_e_recusada(self):
        cliente = ClienteFalso(corpo=self.ALTA, registros=[revisao(HEAD)])
        codigo, saida = rodar(cliente, "prova", "--head", HEAD, "--cobertura", "total", "--publicar")
        self.assertEqual(codigo, 1)
        self.assertIn("não explica o que foi provado", saida)
        self.assertEqual(cliente.escritas, [])

    def test_parcial_e_publicada_mas_o_check_nao_passa(self):
        cliente = ClienteFalso(corpo=self.ALTA, registros=[revisao(HEAD)])
        codigo, saida = rodar(cliente, "prova", "--head", HEAD, "--cobertura", "parcial", "--publicar", nota=self.NOTA)
        self.assertEqual(codigo, 1)
        self.assertIn("prova parcial não vale", saida)
        self.assertEqual(len(cliente.escritas), 1)

    def test_depois_publica_so_quando_a_nota_tem_os_tres_campos(self):
        nota = "Provado agora: testes locais.\nPrimeiro caso real: próxima PR ALTA.\nComo desfazer: reverter."
        for texto, esperado in ((nota, 0), (nota.rsplit("\n", 1)[0], 1)):
            cliente = ClienteFalso(corpo=self.ALTA, registros=[revisao(HEAD)])
            args = ("prova", "--head", HEAD, "--cobertura", "depois", "--publicar")
            codigo, saida = rodar(cliente, *args, nota=texto)
            self.assertEqual(esperado, codigo, saida)
            if esperado:
                self.assertEqual([], cliente.escritas)
                self.assertIn("Como desfazer:", saida)
            else:
                ((_, _, corpo),) = cliente.escritas
                self.assertIn(f"Prova depois de entrar\nHead: {HEAD}\n\n{nota}", corpo["body"])

    def test_head_de_outro_commit_e_recusado(self):
        cliente = ClienteFalso(corpo=self.ALTA)
        codigo, _ = rodar(cliente, "prova", "--head", OUTRO, "--cobertura", "total", "--publicar", nota=self.NOTA)
        self.assertEqual(codigo, 1)
        self.assertEqual(cliente.escritas, [])


class AtualizarProva(unittest.TestCase):
    FIM = "<!-- fim-da-prova-real -->"
    REFS = f"Refs https://github.com/{REPO}/issues/12"

    def publicar(self, cliente, nota=Prova.NOTA):
        return rodar(cliente, "prova", "--head", HEAD, "--cobertura", "total", "--publicar", nota=nota)

    def test_rotulos_da_entrada_conferem_com_exemplos_independentes(self):
        self.assertIn(SEM_ISSUE, CARTAO.splitlines())
        self.assertEqual(f"## {SECAO_DA_PROVA}", prova(HEAD).splitlines()[0])

    def test_duas_atualizacoes_e_repeticao_preservam_o_rodape_inteiro(self):
        for vinculo in (self.REFS, FECHA, self.REFS + "\n" + FECHA, SEM_ISSUE, "- " + FECHA.upper()):
            with self.subTest(vinculo=vinculo):
                antes = "Atenção: ALTA  \r\n\r\n"
                fim = f"\r\n{vinculo}\r\n**Categoria:** conserto\r\nOutra nota.  \r\n## Depois\r\nfim"
                cliente = ClienteFalso(antes + prova(OUTRO) + fim, [revisao(HEAD)])
                for nota in ("Validação A17. ", "Validação B18. ", "Validação B18. "):
                    codigo, saida = self.publicar(cliente, nota + Prova.NOTA)
                    self.assertEqual(codigo, 0, saida)
                    cliente.corpo = cliente.escritas[-1][2]["body"]
                    self.assertTrue(cliente.corpo.startswith(antes))
                    self.assertTrue(cliente.corpo.endswith(fim))
                    self.assertEqual(cliente.corpo.count(self.FIM), 1)
                    self.assertEqual(cliente.corpo.count(nota), 1)
                self.assertEqual(len(cliente.escritas), 2)
                self.assertNotIn("A17", cliente.corpo)
                self.assertNotIn(OUTRO, cliente.corpo)

    def test_preserva_o_separador_da_fabrica_e_verifica_refs_antes_da_releitura(self):
        fim = f"\n---\n\n{self.REFS}\n\nBuilt unattended by [this run](https://example.org/run).\n"
        cliente = ClienteFalso(f"Atenção: ALTA\n{CATEGORIA}\n{prova(OUTRO)}{fim}", [revisao(HEAD)])
        codigo, saida = self.publicar(cliente)
        self.assertEqual(codigo, 0, saida)
        self.assertTrue(cliente.escritas[0][2]["body"].endswith(fim))
        self.assertEqual(cliente.leituras, ["pulls/7", "issues/12", "pulls/7"])

    def test_marcador_separa_texto_livre_da_nota_anterior(self):
        antiga = prova(OUTRO) + "Outra linha antiga.\n" + self.FIM
        fim = "\nProsa fora da prova, sem título nem vínculo.\n"
        cliente = ClienteFalso(Prova.ALTA + antiga + fim, [revisao(HEAD)])
        codigo, saida = self.publicar(cliente)
        self.assertEqual(codigo, 0, saida)
        corpo = cliente.escritas[0][2]["body"]
        self.assertNotIn("Outra linha antiga.", corpo)
        self.assertTrue(corpo.endswith(self.FIM + fim))

    def test_parcial_antiga_com_prosa_sem_marcador_nao_grava(self):
        antiga = f"## Prova real\n\nBLOQUEADA-parcial\nHead: {OUTRO}"
        for separador in ("\n", "\n\n"):
            for inicio, fim in ((Prova.ALTA, ""), ("Atenção: ALTA\n", f"\n{FECHA}\n{CATEGORIA}")):
                with self.subTest(separador=separador, fim=fim):
                    corpo = inicio + antiga + separador + "Preservar o histórico." + fim
                    cliente = ClienteFalso(corpo, [revisao(HEAD)])
                    codigo, saida = self.publicar(cliente)
                    self.assertEqual(cliente.escritas, [])
                    self.assertEqual(codigo, 1)
                    self.assertIn(self.FIM, saida)

    def test_recusa_limite_duvidoso_antes_de_escrever(self):
        antiga = prova(OUTRO)
        for trecho in (
            antiga * 2,
            antiga + "<!-- lembrete -->\n",
            antiga + "### Anexo\n",
            antiga + f"Head: {HEAD}\n" + self.FIM,
            antiga.replace(Prova.NOTA, f"Head: {HEAD}"),
            antiga + "Texto posterior sem limite claro.\n",
            antiga + self.FIM + "\n" + self.FIM,
            self.FIM + "\n" + antiga,
            antiga + "## Outra seção\n" + self.FIM,
            antiga + self.REFS + "\n" + self.FIM,
            antiga + "~~~md\n" + self.FIM + "\n~~~",
            antiga + self.FIM + " texto",
        ):
            with self.subTest(trecho=trecho):
                cliente = ClienteFalso(Prova.ALTA + trecho, [revisao(HEAD)])
                self.assertEqual(self.publicar(cliente)[0], 1)
                self.assertEqual(cliente.escritas, [])

    def test_nota_nao_pode_alterar_limites_ou_vinculos(self):
        for linha in (self.FIM, "## Anexo", "# Anexo", f"### {SECAO_DA_PROVA}", FECHA, self.REFS, CATEGORIA, "~~~"):
            with self.subTest(linha=linha):
                cliente = ClienteFalso(Prova.ALTA, [revisao(HEAD)])
                self.assertEqual(self.publicar(cliente, Prova.NOTA + linha)[0], 1)
                self.assertEqual(cliente.escritas, [])

    def test_nao_grava_corpo_invalido_nem_usa_rodape_para_completar_prova(self):
        for corpo, nota in (
            (Prova.ALTA.replace(FECHA, "Closes #1"), Prova.NOTA),
            (Prova.ALTA.replace(FECHA, ""), Prova.NOTA),
            (Prova.ALTA.replace(CATEGORIA, "Categoria: desconhecida"), Prova.NOTA),
            (Prova.ALTA + prova(OUTRO) + self.FIM + "\n" + "texto " * 20, ""),
        ):
            with self.subTest(corpo=corpo):
                cliente = ClienteFalso(corpo, [revisao(HEAD)])
                self.assertEqual(self.publicar(cliente, nota)[0], 1)
                self.assertEqual(cliente.escritas, [])

    def test_dois_heads_seguidos_substituem_so_o_bloco_marcado(self):
        antiga = secao_da_prova(HEAD, "total", Prova.NOTA)
        fim = "\n\nLinha posterior sem título.\n"
        corpo = Prova.ALTA + antiga + fim
        for head in (OUTRO, HEAD):
            secao = secao_da_prova(head, "total", Prova.NOTA)
            corpo = corpo_com_a_prova(corpo, secao)
            self.assertEqual(corpo, Prova.ALTA + secao + fim)
            self.assertEqual(corpo_com_a_prova(corpo, secao), corpo)

    def test_nota_com_codigo_nao_cria_outra_secao(self):
        cliente = ClienteFalso(Prova.ALTA, [revisao(HEAD)])
        nota = Prova.NOTA + f"~~~md\n## {SECAO_DA_PROVA}\n{FECHA}\n~~~"
        codigo, saida = self.publicar(cliente, nota)
        self.assertEqual(codigo, 0, saida)
        self.assertIn(nota, cliente.escritas[0][2]["body"])

    def test_nao_publica_se_a_prova_nova_ficaria_dentro_de_comentario(self):
        cliente = ClienteFalso(Prova.ALTA + "<!-- modelo", [revisao(HEAD)])
        self.assertEqual(self.publicar(cliente)[0], 1)
        self.assertEqual(cliente.escritas, [])

    def test_nao_troca_uma_secao_antiga_desconhecida(self):
        cliente = ClienteFalso(Prova.ALTA + f"## {SECAO_DA_PROVA}\nAnotações manuais.\n", [revisao(HEAD)])
        self.assertEqual(self.publicar(cliente)[0], 1)
        self.assertEqual(cliente.escritas, [])

    def test_refs_para_pr_recusa_antes_do_patch(self):
        cliente = ClienteFalso(Prova.ALTA.replace(FECHA, self.REFS), [revisao(HEAD)])
        cliente.issue["pull_request"] = {}
        self.assertEqual(self.publicar(cliente)[0], 1)
        self.assertEqual(cliente.escritas, [])

    def com_edicao_concorrente(self, campo, novo):
        cliente = ClienteFalso(Prova.ALTA, [revisao(HEAD)])
        ler = cliente.todas

        def durante_a_leitura(caminho):
            setattr(cliente, campo, novo)
            return ler(caminho)

        cliente.todas = durante_a_leitura
        return cliente

    def test_recusa_se_o_head_ou_o_corpo_mudar_antes_do_patch(self):
        for campo, novo in (("head", OUTRO), ("corpo", Prova.ALTA + " ")):
            with self.subTest(campo=campo):
                cliente = self.com_edicao_concorrente(campo, novo)
                codigo, saida = self.publicar(cliente)
                self.assertEqual(codigo, 1)
                self.assertIn("releia a PR", saida)
                self.assertEqual(cliente.escritas, [])


class CorpoComAProva(unittest.TestCase):
    SECAO = secao_da_prova(HEAD, "total", "nota")

    def test_acrescenta_no_fim_quando_nao_ha_secao(self):
        corpo = corpo_com_a_prova("Atenção: ALTA\n", self.SECAO)
        self.assertEqual(corpo, f"Atenção: ALTA\n\n{self.SECAO}\n")

    def test_troca_a_secao_antiga_e_preserva_a_seguinte(self):
        antigo = f"Atenção: ALTA\n\n{prova(OUTRO)}\n## Depois\n\nfica\n"
        corpo = corpo_com_a_prova(antigo, self.SECAO)
        self.assertNotIn(OUTRO, corpo)
        self.assertIn(f"Head: {HEAD}", corpo)
        self.assertIn("## Depois\n\nfica", corpo)
        self.assertEqual(corpo.count("## Prova real"), 1)

    def test_secao_de_exemplo_em_comentario_html_nao_e_trocada(self):
        modelo = "<!--\n## Prova real\n\nexemplo\n-->\nAtenção: ALTA\n"
        corpo = corpo_com_a_prova(modelo, self.SECAO)
        self.assertTrue(corpo.startswith(modelo.rstrip()))
        self.assertEqual(corpo.count("## Prova real"), 2)

    def test_secao_parcial_usa_a_marca_de_bloqueada(self):
        self.assertIn("BLOQUEADA-parcial", secao_da_prova(HEAD, "parcial", ""))


class Linha(unittest.TestCase):
    def test_main_sem_repositorio_sai_com_2(self):
        saida = io.StringIO()
        original = registrar_na_pr.repositorio_do_origin
        registrar_na_pr.repositorio_do_origin = lambda: None
        try:
            with contextlib.redirect_stdout(saida):
                codigo = registrar_na_pr.main(["conferir", "--pr", "7"], {})
        finally:
            registrar_na_pr.repositorio_do_origin = original
        self.assertEqual(codigo, 2)

    def test_nota_inexistente_sai_com_2(self):
        saida = io.StringIO()
        with tempfile.TemporaryDirectory() as pasta, contextlib.redirect_stdout(saida):
            falta = str(Path(pasta) / "nao-existe.md")
            codigo = registrar_na_pr.main(["revisao", "--pr", "7", "--nota", falta], {"GITHUB_REPOSITORY": REPO})
        self.assertEqual(codigo, 2)


if __name__ == "__main__":
    unittest.main()
