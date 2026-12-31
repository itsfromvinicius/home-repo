import unittest

from scripts.fabrica import diagnostico as d


def falha(log, **campos):
    return d.Falha(**{"execucao": "1", "pr": "ramo-a", "head": "aaa", "log": log, **campos})


def como_no_gh(*linhas):
    return "".join(f"job\tpasso\t2026-12-31T10:00:00.1234567Z {linha}\n" for linha in linhas)


def destino(log, historico=(), **campos):
    return d.diagnosticar(falha(log, **campos), historico).destino


class Tabela(unittest.TestCase):
    def test_passageira_repete(self):
        for linha in (
            "##[error]The hosted runner lost communication with the server.",
            "Error: read ECONNRESET",
            "fatal: unable to access 'u': Could not resolve host: github.com",
            "You've hit your session limit · resets 3pm",
        ):
            with self.subTest(linha):
                self.assertEqual(destino(como_no_gh(linha)), d.REPETIR)

    def test_maquina_caiu_sem_log_repete(self):
        self.assertEqual(destino("", maquina_caiu=True), d.REPETIR)

    def test_workflow_velho_com_codigo_novo_atualiza_o_ramo(self):
        log = como_no_gh("Missing required env var: PROTEGIDA")
        self.assertEqual(destino(log, atras=True), d.ATUALIZAR)

    def test_variavel_faltando_em_ramo_em_dia_e_defeito_da_fabrica(self):
        log = como_no_gh("Missing required env var: PROTEGIDA")
        self.assertEqual(destino(log, atras=False), d.ISSUE)

    def test_variavel_faltando_sem_saber_se_esta_atras_vai_ao_chief(self):
        self.assertEqual(destino(como_no_gh("Missing required env var: PROTEGIDA")), d.CHIEF)

    def test_conflito_com_a_principal_atualiza_o_ramo(self):
        log = como_no_gh("CONFLICT (content): Merge conflict in docs/fabrica.md")
        self.assertEqual(destino(log), d.ATUALIZAR)

    def test_teste_reprovado_na_pr_pede_conserto(self):
        log = como_no_gh("Ran 12 tests in 1.0s", "FAILED (failures=1)")
        self.assertEqual(destino(log), d.CONSERTAR)

    def test_achado_de_revisao_na_pr_pede_conserto(self):
        self.assertEqual(destino("", parecer="FINDINGS"), d.CONSERTAR)

    def test_mutacao_reprovada_na_pr_pede_conserto(self):
        self.assertEqual(destino("", mutacao_reprovada=True), d.CONSERTAR)

    def test_reprovacao_sem_pr_nao_pede_conserto(self):
        self.assertEqual(destino(como_no_gh("FAILED (failures=1)"), sem_pr=True), d.CHIEF)

    def test_pasta_so_para_leitura_e_defeito_da_fabrica(self):
        log = como_no_gh(
            "CONFLICT (content): Merge conflict in scripts/fabrica/passo.py",
            "error: unable to write: Read-only file system",
        )
        self.assertEqual(destino(log), d.ISSUE)

    def test_erro_no_codigo_da_fabrica_abre_issue(self):
        log = como_no_gh(
            "Traceback (most recent call last):",
            '  File "/home/runner/work/r/r/scripts/fabrica/passo.py", line 3, in main',
            "KeyError: 'head'",
        )
        parada = d.diagnosticar(falha(log))
        self.assertEqual((parada.destino, parada.assinatura), (d.ISSUE, "traceback:scripts/fabrica/passo.py:KeyError"))

    def test_teste_que_tambem_falha_na_principal_e_defeito_da_fabrica(self):
        log = como_no_gh("FAIL: test_x (scripts.test_crew.T.test_x)", "FAILED (failures=1)")
        self.assertEqual(destino(log, vermelho_na_principal=True), d.ISSUE)

    def test_decisao_do_dono_pergunta(self):
        for linha in (
            "::error::Missing FACTORY_PAT; no update will be sent.",
            "Missing required env var: CLAUDE_CODE_OAUTH_TOKEN",
            "Your credit balance is too low to access the API",
            "remote: Permission denied. fatal: The requested URL returned error: 403",
            "entrega.Recusa: The agent changed .github, which the factory does not push.",
            "segredo.py: parece chave de API (o valor não é mostrado)",
            "::error::The review of a protected file only reads, but it delivered commits.",
        ):
            with self.subTest(linha):
                self.assertEqual(destino(como_no_gh(linha, "ECONNRESET", "FAILED (errors=1)")), d.PERGUNTAR)

    def test_mudanca_irreversivel_ou_pergunta_aberta_nao_e_consertada(self):
        self.assertEqual(destino(como_no_gh("FAILED (failures=1)"), pede_dono=True), d.PERGUNTAR)

    def test_causa_desconhecida_avisa_o_chief(self):
        self.assertEqual(destino(como_no_gh("Process completed with exit code 1.")), d.CHIEF)


class TextoDoLogEDado(unittest.TestCase):
    def test_o_eco_do_script_no_log_nao_conta(self):
        log = como_no_gh(
            "##[group]Run test -n x",
            "  echo '::error::Missing FACTORY_PAT; no update will be sent.'",
            "  echo ECONNRESET",
            "##[endgroup]",
            "Process completed with exit code 1.",
        )
        self.assertEqual(destino(log), d.CHIEF)

    def test_texto_citado_no_meio_da_linha_nao_vira_causa(self):
        log = como_no_gh("o agente disse: Missing required env var: PROTEGIDA e FAILED (failures=1)")
        self.assertEqual(destino(log, atras=True), d.CHIEF)


class Travas(unittest.TestCase):
    REDE = como_no_gh("Error: read ECONNRESET")
    OUTRA_REDE = como_no_gh("Error: connect ETIMEDOUT")

    def rodar(self, *falhas):
        return [parada.destino for parada in d.em_ordem(falhas)]

    def test_mesma_falha_duas_vezes_seguidas_nao_repete_igual(self):
        falhas = falha(self.REDE), falha(self.REDE, head="bbb")
        self.assertEqual(self.rodar(*falhas), [d.REPETIR, d.CHIEF])

    def test_uma_tentativa_por_causa_no_mesmo_commit(self):
        falhas = falha(self.REDE), falha(self.OUTRA_REDE)
        self.assertEqual(self.rodar(*falhas), [d.REPETIR, d.CHIEF])

    def test_limite_por_pr_vale_entre_commits(self):
        redes = [self.REDE, self.OUTRA_REDE, como_no_gh("HTTP 503"), como_no_gh("overloaded_error")]
        falhas = [falha(log, head=str(n)) for n, log in enumerate(redes)]
        self.assertEqual(self.rodar(*falhas), [d.REPETIR, d.REPETIR, d.REPETIR, d.CHIEF])

    def test_outra_pr_tem_a_propria_conta(self):
        self.assertEqual(self.rodar(falha(self.REDE), falha(self.REDE, pr="ramo-b")), [d.REPETIR, d.REPETIR])

    def test_dez_prs_com_o_mesmo_defeito_geram_uma_issue(self):
        log = como_no_gh("error: Read-only file system")
        paradas = d.em_ordem([falha(log, pr=f"ramo-{n}") for n in range(10)])
        self.assertEqual({p.destino for p in paradas}, {d.ISSUE})
        self.assertEqual(len({d.marca(p) for p in paradas}), 1)
        issues = [{"number": 7, "body": "outra"}, {"number": 8, "body": f"x\n{d.marca(paradas[0])}\n"}]
        self.assertEqual(d.issue_do_defeito(paradas[9], issues), 8)
        self.assertIsNone(d.issue_do_defeito(paradas[9], issues[:1]))

    def test_pergunta_ao_dono_nao_vira_outra_coisa_quando_se_repete(self):
        log = como_no_gh("Your credit balance is too low")
        self.assertEqual(self.rodar(falha(log), falha(log)), [d.PERGUNTAR, d.PERGUNTAR])


class Limites(unittest.TestCase):
    def tentadas(self, causa, quantas, **campos):
        base = {"causa": causa, "destino": d.CONSERTAR, "assinatura": "outra", "pr": "ramo-a", "head": "zzz"}
        return [d.Parada(**{**base, **campos})] * quantas

    def test_cada_causa_para_no_seu_limite(self):
        casos = (
            ("reprovação", 2, {"log": como_no_gh("FAILED (errors=1)")}, d.CONSERTAR),
            ("conflito", 2, {"log": como_no_gh("Automatic merge failed")}, d.ATUALIZAR),
            ("ramo velho", 1, {"log": como_no_gh("Missing required env var: X"), "atras": True}, d.ATUALIZAR),
            ("passageira", 3, {"log": como_no_gh("ECONNRESET", "Error: ECONNRESET")}, d.REPETIR),
        )
        for causa, limite, campos, automatico in casos:
            with self.subTest(causa):
                for antes, esperado in ((limite - 1, automatico), (limite, d.CHIEF), (limite + 1, d.CHIEF)):
                    parada = d.diagnosticar(falha(**campos), self.tentadas(causa, antes))
                    self.assertEqual(parada.destino, esperado, antes)

    def test_so_tentativa_automatica_da_mesma_causa_pr_e_commit_conta(self):
        for campos in (
            {"causa": "a"},
            {"causa": "z"},
            {"destino": d.CHIEF},
            {"pr": "ramo-z"},
            {"pr": "ramo-0"},
        ):
            with self.subTest(campos):
                historico = self.tentadas(**{"causa": "conflito", "quantas": 3, "head": "aaa", **campos})
                parada = d.diagnosticar(falha(como_no_gh("Automatic merge failed")), historico)
                self.assertEqual(parada.destino, d.ATUALIZAR)
        for head in ("000", "zzz"):
            historico = self.tentadas("conflito", 1, head=head)
            self.assertEqual(d.diagnosticar(falha("Automatic merge failed"), historico).destino, d.ATUALIZAR)

    def test_mais_de_uma_tentativa_no_commit_tambem_para(self):
        historico = self.tentadas("passageira", 2, head="aaa")
        self.assertEqual(d.diagnosticar(falha("Error: ECONNRESET"), historico).destino, d.CHIEF)

    def test_so_a_ultima_assinatura_igual_para(self):
        igual = self.tentadas("x", 1, assinatura="conflito com a principal")
        for assinatura in ("aaa", "zzz"):
            outra = self.tentadas("x", 1, assinatura=assinatura)
            conflito = falha("Automatic merge failed")
            self.assertEqual(d.diagnosticar(conflito, igual + outra).destino, d.ATUALIZAR)
            self.assertEqual(d.diagnosticar(conflito, outra + igual).destino, d.CHIEF)


class Assinaturas(unittest.TestCase):
    def test_cada_assinatura_diz_o_que_falhou(self):
        casos = (
            (como_no_gh("FAIL: test_x (scripts.test_crew.T.test_x)"), "teste scripts.test_crew.T.test_x test_x"),
            (como_no_gh("Missing required env var: PROTEGIDA"), "variável PROTEGIDA"),
            (como_no_gh("FAILED (errors=2)"), "teste"),
        )
        for log, assinatura in casos:
            with self.subTest(assinatura):
                self.assertEqual(d.diagnosticar(falha(log)).assinatura, assinatura)

    def test_parecer_limpo_nao_e_achado(self):
        for parecer in ("CLEAN", "UNKNOWN"):
            self.assertEqual(destino("", parecer=parecer), d.CHIEF)

    def test_le_o_log_depois_do_eco_e_com_prefixo_do_gh(self):
        log = como_no_gh("##[group]Run x", "echo", "##[endgroup]", "x")
        self.assertEqual(d.linhas(log), ["x"])
        self.assertEqual(d.linhas("j\tp\t\ufeff2026-12-31T10:00:00.1Z x"), ["x"])
        self.assertEqual(d.linhas("j\tp\t2026-12-31T10:00:00Z a\tb"), ["a\tb"])


if __name__ == "__main__":
    unittest.main()
