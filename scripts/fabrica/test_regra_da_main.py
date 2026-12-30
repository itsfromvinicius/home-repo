import contextlib
import io
import json
import unittest
from unittest import mock

from scripts.fabrica import __main__ as comando
from scripts.fabrica import ligar
from scripts.fabrica.regra_da_main import REGRA, Troca, regra_da_main, trocar_protecao
from scripts.freios.instalar import APP_DO_ACTIONS, Falha

SLUG = "dono/alvo"
APP = 4242
ANTIGA = f"repos/{SLUG}/branches/principal/protection"
CRIAR, TIRAR = ("POST", f"repos/{SLUG}/rulesets"), ("DELETE", ANTIGA)


def protecao(*nomes, **outros):
    checks = [{"context": nome, "app_id": APP_DO_ACTIONS} for nome in nomes]
    return {
        "url": "https://api.github.com/x",
        "required_status_checks": {"strict": True, "checks": checks},
        "enforce_admins": {"enabled": False},
        "allow_force_pushes": {"enabled": False},
        **outros,
    }


class GitHubFalso:
    def __init__(self, antiga=None, estraga=None):
        self.antiga, self.regra, self.estraga, self.mudancas = antiga, None, estraga or {}, []

    def __call__(self, pedido, entrada=None, **_):
        if pedido[:3] == ["gh", "repo", "view"]:
            return "principal\n"
        if pedido[2] == "-X":
            return self.mudar(pedido[3], pedido[4], entrada)
        if pedido[2] == ANTIGA:
            if self.antiga is None:
                raise Falha("Branch not protected (HTTP 404)")
            return json.dumps(self.antiga)
        if pedido[2] == f"repos/{SLUG}":
            ligada = {"status": "enabled"}
            return json.dumps(
                {"security_and_analysis": {"secret_scanning": ligada, "secret_scanning_push_protection": ligada}}
            )
        if "?per_page" in pedido[2]:
            return json.dumps([{"id": 1, "name": "outra"}] + ([{"id": 7, "name": REGRA}] if self.regra else []))
        return json.dumps(self.regra)

    def mudar(self, metodo, caminho, entrada):
        self.mudancas.append((metodo, caminho))
        if metodo == "DELETE":
            self.antiga = None
        else:
            self.regra = {**json.loads(entrada), "id": 7, **self.estraga}
        return ""

    def checks(self):
        parametros = next(r["parameters"] for r in self.regra["rules"] if r["type"] == "required_status_checks")
        return [c["context"] for c in parametros["required_status_checks"]]


class TrocarProtecao(unittest.TestCase):
    def trocar(self, github, aplicar=True, app=APP):
        saida = io.StringIO()
        trocar_protecao(Troca(SLUG, app), aplicar, saida, github)
        return saida.getvalue()

    def test_cria_o_ruleset_e_so_depois_tira_a_antiga(self):
        github = GitHubFalso(protecao("Testes", "Freios"))
        self.trocar(github)
        self.assertEqual(github.mudancas, [CRIAR, TIRAR])
        self.assertEqual(github.checks(), ["Testes", "Freios"])
        self.assertEqual(
            github.regra["bypass_actors"], [{"actor_id": APP, "actor_type": "Integration", "bypass_mode": "always"}]
        )
        self.assertEqual(
            [r["type"] for r in github.regra["rules"]], ["deletion", "non_fast_forward", "required_status_checks"]
        )
        parametros = github.regra["rules"][2]["parameters"]
        self.assertTrue(parametros["strict_required_status_checks_policy"])
        self.assertEqual(parametros["required_status_checks"][0]["integration_id"], APP_DO_ACTIONS)
        self.assertEqual((github.regra["enforcement"], github.regra["target"]), ("active", "branch"))
        self.assertEqual(github.regra["conditions"]["ref_name"]["include"], ["~DEFAULT_BRANCH"])

    def test_sem_aplicar_so_mostra(self):
        github = GitHubFalso(protecao("Testes"))
        texto = self.trocar(github, aplicar=False)
        self.assertEqual(github.mudancas, [])
        self.assertLess(texto.index("faria: POST"), texto.index("faria: DELETE"))

    def test_ruleset_que_nao_ficou_certo_deixa_a_antiga(self):
        for estrago in ({"enforcement": "disabled"}, {"bypass_actors": []}, {"rules": [{"type": "deletion"}]}):
            with self.subTest(estrago):
                github = GitHubFalso(protecao("Testes"), estrago)
                with self.assertRaisesRegex(Falha, "não toquei na proteção antiga"):
                    self.trocar(github)
                self.assertIsNotNone(github.antiga)

    def test_segunda_rodada_nao_muda_nada(self):
        github = GitHubFalso(protecao("Testes"))
        self.trocar(github)
        github.mudancas.clear()
        self.assertIn("em dia", self.trocar(github))
        self.assertEqual(github.mudancas, [])

    def test_retoma_quando_parou_antes_de_tirar_a_antiga(self):
        github = GitHubFalso(protecao("Testes"))
        self.trocar(github)
        github.antiga = protecao("Testes")
        github.mudancas.clear()
        self.trocar(github)
        self.assertEqual(github.mudancas, [TIRAR])

    def test_conserta_quem_pula_e_mantem_check_posto_no_ruleset(self):
        github = GitHubFalso(protecao("Testes"))
        self.trocar(github)
        github.regra["bypass_actors"].append({"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "always"})
        github.regra["rules"][2]["parameters"]["required_status_checks"].append({"context": "CodeScene"})
        github.mudancas.clear()
        self.trocar(github)
        self.assertEqual(github.mudancas, [("PUT", f"repos/{SLUG}/rulesets/7")])
        self.assertEqual(github.checks(), ["Testes", "CodeScene"])
        self.assertEqual([quem["actor_id"] for quem in github.regra["bypass_actors"]], [APP])

    def test_respeita_regra_adicional(self):
        github = GitHubFalso(protecao("Testes"))
        self.trocar(github)
        github.regra["rules"].append({"type": "required_signatures"})
        github.mudancas.clear()
        with self.assertRaises(Falha):
            self.trocar(github)
        self.assertEqual(github.mudancas, [])
        self.assertIn({"type": "required_signatures"}, github.regra["rules"])

    def test_confere_a_origem_atual(self):
        class Atualizado(GitHubFalso):
            def mudar(self, metodo, caminho, entrada):
                if metodo == "POST":
                    self.antiga = protecao("A", "Novo")
                return super().mudar(metodo, caminho, entrada)

        github = Atualizado(protecao("A"))
        with self.assertRaises(Falha):
            self.trocar(github)
        self.assertEqual(github.mudancas, [CRIAR])
        self.assertEqual(github.antiga, protecao("A", "Novo"))

    def test_confere_o_ramo_atual(self):
        github = GitHubFalso(protecao("A"))

        def consultar(pedido, *args, **kwargs):
            if github.mudancas and pedido[:3] == ["gh", "repo", "view"]:
                return "outro"
            return github(pedido, *args, **kwargs)

        with self.assertRaises(Falha):
            self.trocar(consultar)
        self.assertEqual(github.mudancas, [CRIAR])
        self.assertEqual(github.antiga, protecao("A"))

    def test_para_se_a_antiga_tem_algo_que_o_ruleset_nao_leva(self):
        for extra in (
            {"required_pull_request_reviews": {"url": "x"}},
            {"required_signatures": {"url": "x", "enabled": True}},
        ):
            with self.subTest(extra):
                github = GitHubFalso(protecao("Testes", **extra))
                with self.assertRaisesRegex(Falha, next(iter(extra))):
                    self.trocar(github)
                self.assertEqual(github.mudancas, [])
        self.trocar(GitHubFalso(protecao("Testes", required_signatures={"enabled": False})))

    def test_recusa_o_app_do_actions_e_main_sem_checks(self):
        for app in (APP_DO_ACTIONS, 0):
            with self.subTest(app), self.assertRaisesRegex(Falha, "não serve"):
                self.trocar(GitHubFalso(protecao("Testes")), app=app)
        for antiga in (None, protecao()):
            with self.subTest(antiga), self.assertRaisesRegex(Falha, "nenhum check"):
                self.trocar(GitHubFalso(antiga))


class CoberturaDaPrincipal(unittest.TestCase):
    def setUp(self):
        self.github = GitHubFalso()
        checks = [(nome, APP_DO_ACTIONS) for nome in ligar.CHECKS]
        self.github.regra = regra_da_main(APP, checks, True)

    def avaliar(self, principal="principal", ramo="principal"):
        def ler(pedido):
            if pedido[:3] == ["gh", "repo", "view"]:
                self.assertEqual(pedido[3:], [SLUG, "--json", "defaultBranchRef", "-q", ".defaultBranchRef.name"])
                return principal + "\n"
            self.assertEqual(pedido[:2], ["gh", "api"])
            self.assertEqual(len(pedido), 3)
            return self.github(pedido)

        return ligar.protecao_que_falta(SLUG, ramo, ler)

    def test_aceita_o_alvo_do_produtor(self):
        self.assertEqual(self.avaliar(), [])

    def test_outra_branch_nao_protege_a_principal(self):
        self.github.regra["conditions"]["ref_name"]["include"] = ["refs/heads/outra"]
        with self.assertRaises(Falha):
            self.avaliar()

    def test_recusa_exclusao_e_seletores_ambiguos(self):
        for mudanca in (
            {"exclude": ["refs/heads/principal"]},
            {"exclude": ["~DEFAULT_BRANCH"]},
            {"include": ["~DEFAULT_BRANCH", "refs/heads/outra"]},
            {"include": "~DEFAULT_BRANCH"},
            {"include": []},
        ):
            with self.subTest(mudanca=mudanca), self.assertRaises(Falha):
                self.github.regra["conditions"]["ref_name"] = {"include": ["~DEFAULT_BRANCH"], "exclude": [], **mudanca}
                self.avaliar()

    def test_recusa_condicoes_ausentes_ou_incertas(self):
        self.github.regra.pop("conditions")
        with self.assertRaises(Falha):
            self.avaliar()
        for condicoes in (None, {}, {"ref_name": {"include": ["~DEFAULT_BRANCH"]}}):
            with self.subTest(condicoes=condicoes), self.assertRaises(Falha):
                self.github.regra["conditions"] = condicoes
                self.avaliar()

    def test_recusa_alvo_de_tag(self):
        self.github.regra["target"] = "tag"
        with self.assertRaises(Falha):
            self.avaliar()

    def test_confirma_a_principal_atual(self):
        for principal in ("outra", "", "principal\noutra"):
            with self.subTest(principal=principal), self.assertRaises(Falha):
                self.avaliar(principal)

    def test_recusa_ramo_desconhecido(self):
        with mock.patch.object(ligar, "protecao_atual", return_value=None), self.assertRaises(Falha):
            self.avaliar("", "")

    def test_so_observar_nao_protege(self):
        for modo in ("evaluate", None):
            with self.subTest(modo=modo), self.assertRaises(Falha):
                self.github.regra["enforcement"] = modo
                self.avaliar()

    def test_confere_perfil_da_regra(self):
        app = self.github.regra["bypass_actors"][0]
        papel = {"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "always"}
        for atores in ([app, papel], [papel], [dict(app, actor_id=APP_DO_ACTIONS)], [], None):
            with self.subTest(atores=atores), self.assertRaises(Falha):
                self.github.regra["bypass_actors"] = atores
                self.avaliar()

    def test_classica_valida_dispensa_regra(self):
        self.github.antiga = protecao(*ligar.CHECKS, enforce_admins={"enabled": True})
        self.github.regra["target"] = "tag"
        self.assertEqual(self.avaliar(), [])


class LigarDepoisDaTroca(unittest.TestCase):
    def trocado(self, *checks):
        github = GitHubFalso(protecao(*checks))
        trocar_protecao(Troca(SLUG, APP), True, io.StringIO(), github)
        return github

    def test_nao_recria_a_antiga(self):
        self.assertEqual(ligar.protecao_que_falta(SLUG, "principal", self.trocado(*ligar.CHECKS)), [])

    def test_check_da_fabrica_fora_do_ruleset_para_e_diz_qual(self):
        with self.assertRaisesRegex(Falha, ligar.CHECKS[1]):
            ligar.protecao_que_falta(SLUG, "principal", self.trocado(ligar.CHECKS[0]))

    def test_ruleset_desligado_nao_conta_como_protecao(self):
        github = self.trocado(*ligar.CHECKS)
        github.regra["enforcement"] = "disabled"
        self.assertEqual(ligar.protecao_que_falta(SLUG, "principal", github)[0][:2], ("PUT", ANTIGA))


class Comando(unittest.TestCase):
    def chamar(self, *extras):
        with contextlib.ExitStack() as pilha:
            pilha.enter_context(mock.patch.object(comando, "com_o_repo", lambda _slug, saida, fazer: fazer(saida)))
            troca = pilha.enter_context(mock.patch.object(comando, "trocar_protecao"))
            self.assertEqual(comando.main(["trocar-protecao", SLUG, "--app", str(APP), *extras]), 0)
        return troca.call_args.args[:2]

    def test_so_aplica_quando_pedem(self):
        self.assertEqual(self.chamar(), (Troca(SLUG, APP), False))
        self.assertEqual(self.chamar("--aplicar"), (Troca(SLUG, APP), True))


if __name__ == "__main__":
    unittest.main()
