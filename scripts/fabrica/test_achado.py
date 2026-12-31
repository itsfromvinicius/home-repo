import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.fabrica import achado, entrada, fila, porteiro
from scripts.freios.github_api import ErroDoGitHub

REPO = "dono/repo"
URL = f"https://github.com/{REPO}/pull/"
MARCA = "<!-- achado:0123456789ab -->"


def corpo(numero=858):
    return f"PR: {URL}{numero}\nOnde: a.py:3\n\nquebra\n\n{MARCA}"


def pr(estado="open", merged=False, base="main"):
    return {"state": estado, "merged": merged, "base": {"ref": base, "repo": {"default_branch": "main"}}}


def arvore(*nomes, cortada=False):
    return {"truncated": cortada, "tree": [{"path": nome} for nome in nomes]}


ABERTA, ENTROU, FECHADA = pr(), pr("closed", True), pr("closed")


def issue_atual(**mudancas):
    return {"body": corpo(), "state": "open", "labels": [{"name": fila.IMPLEMENTAR}], "comments": 0, **mudancas}


def cliente_com(prs, comentarios=(), issue=None, main=None):
    cliente = mock.Mock(repositorio=REPO)

    def consultar(metodo, rota):
        if rota == "git/trees/HEAD?recursive=1":
            if isinstance(main, Exception):
                raise main
            return main or arvore("outro.py")
        if rota == "issues/9":
            return issue_atual(body="um pedido comum")
        if rota == "issues/7":
            return issue or issue_atual()
        return prs[int(rota.split("/")[1])]

    cliente.pedir.side_effect = consultar
    cliente.todas.side_effect = lambda rota: list(comentarios) if rota.endswith("comments") else []
    return cliente


def comentario(numero, quem="OWNER"):
    return {"body": f"PR: {URL}{numero}\nOnde: a.py:3", "author_association": quem}


def pedido(numero=7, texto=None):
    return fila.Pedido(numero, "01", frozenset({fila.IMPLEMENTAR}), corpo() if texto is None else texto)


class NaFila(unittest.TestCase):
    def test_pr_aberta_espera_e_pr_mesclada_libera(self):
        self.assertEqual(set(), fila.livres(cliente_com({858: ABERTA}), [pedido()], 3))
        self.assertEqual({7}, fila.livres(cliente_com({858: ENTROU}), [pedido()], 3))

    def test_quem_espera_nao_gasta_a_vaga_de_outra_issue(self):
        fila_atual = [pedido(), pedido(9, "um pedido comum")]
        self.assertEqual({9}, fila.livres(cliente_com({858: ABERTA}), fila_atual, 1))

    def test_pr_que_entrou_em_outra_branch_ainda_nao_esta_na_main(self):
        for base in ("develop", "outra"):
            with self.subTest(base=base):
                cliente = cliente_com({858: pr("closed", True, base)})
                self.assertEqual(set(), fila.livres(cliente, [pedido()], 1))

    def test_outra_pr_do_mesmo_achado_ja_mesclada_libera(self):
        cliente = cliente_com({858: ABERTA, 864: ENTROU}, [comentario(864)])
        self.assertEqual({7}, fila.livres(cliente, [pedido()], 1))

    def test_comentario_de_quem_nao_e_da_casa_nao_libera(self):
        cliente = cliente_com({858: ABERTA, 864: ENTROU}, [comentario(864, "NONE")])
        self.assertEqual(set(), fila.livres(cliente, [pedido()], 1))

    def test_fecha_o_achado_cuja_pr_saiu_sem_entrar(self):
        cliente, escrita = cliente_com({858: FECHADA}), mock.Mock()
        comum = pedido(9, "um pedido comum")
        self.assertEqual([comum], achado.descartar(cliente, escrita, [pedido(), comum]))
        fechou, comentou = escrita.pedir.call_args_list
        self.assertIn("<!-- factory:status -->", comentou.args[2]["body"])
        self.assertEqual(("POST", "issues/7/comments"), comentou.args[:2])
        self.assertIn(f"{URL}858", comentou.args[2]["body"])
        self.assertEqual(("PATCH", "issues/7"), fechou.args[:2])
        self.assertEqual("closed", fechou.args[2]["state"])
        self.assertEqual("not_planned", fechou.args[2]["state_reason"])

    def rodada_da_1071(self, main, texto=None, comentarios=()):
        texto = texto or corpo(678).replace("a.py:3", "scripts/linkedin_direto.py:11")
        cliente = cliente_com({678: FECHADA}, comentarios, issue_atual(body=texto), main)
        escrita, achada = mock.Mock(), pedido(texto=texto)
        vivos = achado.descartar(cliente, escrita, [achada])
        return bool(vivos), fila.livres(cliente, vivos, 1), [um.args for um in escrita.pedir.call_args_list]

    def test_1071_arquivo_na_main_libera_para_implementar(self):
        na_main = arvore("scripts/linkedin_direto.py")
        self.assertEqual((True, {7}, []), self.rodada_da_1071(na_main))
        cortada = arvore("scripts/linkedin_direto.py", cortada=True)
        self.assertEqual((True, {7}, []), self.rodada_da_1071(cortada))
        for texto in (corpo(678).replace("a.py", "./b.py"), corpo(678) + "\nOnde: b.py:1"):
            self.assertEqual((True, {7}, []), self.rodada_da_1071(arvore("b.py"), texto))

    def test_arquivo_fora_da_main_fecha(self):
        vivo, livres, escritas = self.rodada_da_1071(arvore("scripts/outro.py"))
        self.assertEqual((False, set()), (vivo, livres))
        self.assertEqual("closed", escritas[0][2]["state"])

    def test_erro_de_leitura_nao_fecha_e_tenta_na_proxima_rodada(self):
        for erro in (ErroDoGitHub("503"), TimeoutError()):
            self.assertEqual((True, set(), []), self.rodada_da_1071(erro))

    def test_sem_como_saber_avisa_uma_vez_na_issue(self):
        ausente = arvore("scripts/outro.py")
        casos = (
            (ausente, corpo(678).replace("Onde:", "Lugar:")),
            (ausente, corpo(678).replace("a.py:3", "a.py")),
            (arvore("scripts/outro.py", cortada=True), None),
        )
        for main, texto in casos:
            with self.subTest(texto=texto):
                vivo, livres, escritas = self.rodada_da_1071(main, texto)
                self.assertEqual((True, set()), (vivo, livres))
                ((metodo, rota, dados),) = escritas
                self.assertEqual(("POST", "issues/7/comments"), (metodo, rota))
                self.assertIn("Onde:", dados["body"])
                self.assertIn(f"{URL}678", dados["body"])
                aviso = {**dados, "author_association": "OWNER"}
                self.assertEqual([], self.rodada_da_1071(main, texto, [aviso])[2])
                de_fora = {**dados, "author_association": "NONE"}
                self.assertEqual(1, len(self.rodada_da_1071(main, texto, [de_fora])[2]))

    def test_nao_fecha_enquanto_alguma_pr_do_achado_vive(self):
        cliente, escrita = cliente_com({858: FECHADA, 864: ABERTA}, [comentario(864)]), mock.Mock()
        self.assertEqual([pedido()], achado.descartar(cliente, escrita, [pedido()]))
        escrita.pedir.assert_not_called()

    def test_o_achado_fechado_nao_engole_o_mesmo_erro_numa_pr_nova(self):
        escrita = mock.Mock()
        achado.descartar(cliente_com({858: FECHADA}), escrita, [pedido()])
        guardado = escrita.pedir.call_args_list[0].args[2]["body"]
        self.assertNotIn(MARCA, guardado)
        self.assertIn(corpo().replace(MARCA, "<!-- achado-abandonado:0123456789ab -->"), guardado)

    def test_a_volta_da_fila_fecha_o_abandonado_sem_promover(self):
        leitura, escrita = cliente_com({858: FECHADA}), mock.Mock()
        with (
            mock.patch.object(fila, "Cliente", side_effect=[leitura, escrita]),
            mock.patch.object(fila, "prs_abertas", return_value=[]),
            mock.patch.object(fila, "issues_com", return_value={}),
            mock.patch.object(fila, "pedidos", return_value=[pedido()]),
        ):
            fila.main({"BASE_REF": "main", "FILA_PAT": "escrita"}, "reconciliar")
        self.assertEqual(["PATCH", "POST"], [um.args[0] for um in escrita.pedir.call_args_list])

    def test_rele_issue_antes_de_fechar_e_nao_escreve_se_mudou(self):
        for atual in (
            issue_atual(body=corpo() + "nota nova"),
            issue_atual(body=corpo().removesuffix(MARCA)),
            issue_atual(labels=[]),
            issue_atual(labels=[{"name": fila.IMPLEMENTAR}, {"name": fila.ATIVA}]),
            issue_atual(state="closed"),
        ):
            with self.subTest(atual=atual):
                escrita = mock.Mock()
                achado.descartar(cliente_com({858: FECHADA}, issue=atual), escrita, [pedido()])
                escrita.pedir.assert_not_called()

    def test_registrador_citou_outra_pr_antes_do_fechamento(self):
        for nova in (ABERTA, ENTROU):
            with self.subTest(nova=nova):
                cliente, escrita = cliente_com({858: FECHADA, 864: nova}), mock.Mock()
                cliente.todas.side_effect = [[], [comentario(864)]]
                self.assertEqual([], achado.descartar(cliente, escrita, [pedido()]))
                escrita.pedir.assert_not_called()

    def test_reabertura_da_pr_e_erro_de_leitura_impedem_fechamento(self):
        cliente, escrita = cliente_com({}), mock.Mock()
        cliente.pedir.side_effect = [FECHADA, arvore(), issue_atual(), ABERTA]
        achado.descartar(cliente, escrita, [pedido()])
        escrita.pedir.assert_not_called()
        cliente.pedir.side_effect = [FECHADA, arvore(), issue_atual(), OSError()]
        with self.assertRaises(OSError):
            achado.descartar(cliente, escrita, [pedido()])
        escrita.pedir.assert_not_called()

    def test_comentario_chegou_durante_a_releitura(self):
        cliente, escrita = cliente_com({}), mock.Mock()
        cliente.pedir.side_effect = [FECHADA, arvore(), issue_atual(), FECHADA, arvore(), issue_atual(comments=1)]
        achado.descartar(cliente, escrita, [pedido()])
        escrita.pedir.assert_not_called()

    def test_falha_ao_fechar_nao_repete_aviso(self):
        cliente, escrita = cliente_com({858: FECHADA}), mock.Mock()
        escrita.pedir.side_effect = OSError()
        for _ in range(3):
            with self.assertRaises(OSError):
                achado.descartar(cliente, escrita, [pedido()])
        self.assertEqual(["PATCH"] * 3, [um.args[0] for um in escrita.pedir.call_args_list])

    def test_so_aceita_origem_da_casa_no_inicio_da_linha(self):
        for texto in (corpo().replace(REPO, "outro/repo"), "nota: " + corpo()):
            with self.subTest(texto=texto):
                cliente = cliente_com({858: FECHADA})
                self.assertEqual((achado.PRONTO, None), achado.na_fila(cliente, pedido(texto=texto)))
                cliente.pedir.assert_not_called()

    def test_aviso_cita_primeira_pr_fechada(self):
        texto = corpo() + "\n" + corpo(864)
        self.assertEqual(
            (achado.ABANDONADO, 858), achado.na_fila(cliente_com({858: FECHADA, 864: FECHADA}), pedido(texto=texto))
        )

    def test_comentarios_da_equipe_sem_reler_as_prs_vistas(self):
        for quem in ("MEMBER", "COLLABORATOR"):
            notas = [{"body": None, "author_association": quem}, comentario(858), comentario(864, quem)]
            cliente = cliente_com({858: FECHADA, 864: ABERTA}, notas)
            self.assertEqual((achado.ESPERA, 864), achado.na_fila(cliente, pedido()))
            self.assertEqual(2, cliente.pedir.call_count)
        cliente = cliente_com({858: ENTROU})
        self.assertEqual((achado.PRONTO, 858), achado.na_fila(cliente, pedido()))
        cliente.todas.assert_not_called()

    def test_o_pedido_leva_o_corpo_da_issue(self):
        cliente = mock.Mock()
        cliente.todas.return_value = [
            {"event": "labeled", "label": {"name": fila.ESPERA}, "created_at": "01", "actor": {"id": 1}}
        ]
        issue = {"labels": [{"name": fila.ESPERA}], "user": {"id": 1}, "body": corpo()}
        with (
            mock.patch.object(fila, "issues_com", side_effect=[{7: issue}, {}]),
            mock.patch.object(fila, "pode_pedir", return_value=lambda _: True),
        ):
            self.assertEqual(corpo(), fila.pedidos(cliente, [], {})[0].corpo)


class SemFila(unittest.TestCase):
    def liberar(self, da_pr, etiqueta=fila.IMPLEMENTAR, **ambiente):
        evento = {
            "action": "labeled",
            "label": {"name": etiqueta},
            "sender": {"login": "dono"},
            "issue": {"number": 7, "state": "open", "user": {"login": "dono"}, "body": corpo()},
        }
        respostas = {
            f"repos/{REPO}/pulls/858": da_pr,
            f"repos/{REPO}/issues/7": {**evento["issue"], "labels": [evento["label"]]},
        }
        with (
            tempfile.TemporaryDirectory() as pasta,
            mock.patch.object(entrada, "permissao_por_id", return_value="admin"),
            mock.patch.object(entrada, "execucoes_de_hoje", return_value=0),
            mock.patch.object(entrada, "gh", side_effect=respostas.__getitem__),
            mock.patch.object(entrada, "paginas", return_value=[]),
        ):
            entrou, saida = Path(pasta) / "evento.json", Path(pasta) / "saida"
            entrou.write_text(json.dumps(evento), encoding="utf-8")
            base = {
                "GITHUB_EVENT_PATH": str(entrou),
                "GITHUB_OUTPUT": str(saida),
                "GITHUB_REPOSITORY": REPO,
                "GITHUB_RUN_ATTEMPT": "1",
                "FABRICA_AGENTES": porteiro.LIGADA,
            }
            entrada.liberar({**base, **ambiente})
            return saida.read_text(encoding="utf-8")

    def test_exploracao_nao_espera_e_issue_sem_corpo_nao_e_achado(self):
        self.assertEqual("liberado=sim\n", self.liberar(ABERTA, etiqueta="agent:explore"))
        self.assertIsNone(entrada.falta_no_achado(REPO, {"body": None}))

    def test_sem_fila_a_pr_aberta_recusa_e_diz_qual(self):
        self.assertIn("motivo=o achado espera a PR #858 entrar", self.liberar(ABERTA))

    def test_sem_fila_a_pr_mesclada_libera(self):
        self.assertEqual("liberado=sim\n", self.liberar(ENTROU))

    def test_sem_fila_a_pr_fechada_recusa(self):
        self.assertIn("motivo=a PR #858 do achado fechou sem entrar", self.liberar(FECHADA))

    def test_com_fila_o_porteiro_deixa_a_fila_guardar_o_pedido(self):
        self.assertEqual("liberado=sim\n", self.liberar(ABERTA, FABRICA_FILA="ligada"))


if __name__ == "__main__":
    unittest.main()
