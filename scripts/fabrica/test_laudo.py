import io
import json
import os
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest import main, mock

from scripts.fabrica import (
    destravar,
    entrada,
    estado,
    fila,
    historico_paradas,
    laudo,
    recibo,
    resolvido,
    retorno,
    tentativas,
)
from scripts.fabrica import diagnostico as d
from scripts.fabrica.test_destravar import AGORA, HEAD, NOVO, Base, GitHub

SEM = d.Diagnostico(d.SEM_COMMIT, "sem-commit", "o passo falhou")
COMUM = {"causa": "Faltou dizer o arquivo.", "prova": "linha 3 do log.", "proximo": "Mude `a.py`."}
COMUM |= {"prevencao": "Nomear o arquivo no pedido."}
CAUSA = {"chave": "falta-o-arquivo", "titulo": "Dizer o arquivo", "destinos": ["regra"]}
RETOMAR = COMUM | CAUSA | {"destino": "retomar", "depende": "nao"}
PARAR = COMUM | {"destino": "parar"}
PERGUNTA = {"area": "dinheiro", "pergunta": "Pode gastar?", "recomendacao": "Não gastar."}
PESSOA = COMUM | CAUSA | PERGUNTA | {"destino": "pessoa"}
RESOLVIDO = COMUM | CAUSA | {"destino": "resolvido", "commit": "a" * 40, "teste": "scripts.fabrica.test_x"}


class Api(GitHub):
    def pedir(self, metodo, rota, corpo=None):
        if rota.startswith("actions/workflows/freios.yml/"):
            return {"workflow_runs": []}
        if rota.startswith("issues?state=all&"):
            return []
        return super().pedir(metodo, rota, corpo)

    def escrever(self, metodo, rota, corpo):
        if rota == "issues":
            self.escritas.append((metodo, rota, corpo))
            return {"number": 90}
        if metodo == "PATCH":
            self.escritas.append((metodo, rota, corpo))
            self.comentarios[int(rota.split("/")[-1])].update(corpo)
            return
        super().escrever(metodo, rota, corpo)
        for numero, item in enumerate(self.comentarios):
            item["id"] = numero


class Diagnostico(Base):
    achado = SEM

    def setUp(self):
        super().setUp()
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        lida = d.Execucao("issues", "main", "failure", frozenset(), "x" * 40000 + "fim do log")
        for alvo, nome, troca in (
            (laudo, "DOSSIE", self.pasta / "dossie"),
            (entrada, "ler_issue", lambda repo, numero: dict(title="Pedido", body="Faça", comments=[])),
            (entrada, "implementando", lambda repo, numero: False),
            (retorno, "comentarios_da_pr", lambda *a: []),
            (retorno, "achados", lambda repo, numero, head, falas: f"achado em {head}"),
            (estado, "gh", lambda *a: "diferença"),
        ):
            self.enterContext(mock.patch.object(alvo, nome, troca))
        self.lida = lida

    def parar_em(self, da_pr):
        self.api = Api(da_pr, "agent-implement-pr.yml")
        self.falhar()

    def contexto(self):
        ambiente = dict(FABRICA_DESTRAVA="ligada", FABRICA_FILA="ligada", FABRICA_TETO="20")
        return destravar.Contexto(self.api, self.api, ambiente, AGORA)

    def escolher(self):
        with mock.patch.object(d, "ler", lambda numero, vez: self.assertEqual(("55", "1"), (numero, vez)) or self.lida):
            return laudo.escolher(self.contexto())

    def aplicar(self, dito, conferido=None, execucao="55:1"):
        with redirect_stdout(io.StringIO()):
            laudo.aplicar(self.contexto(), (7, execucao), dito, conferido or {})

    def ultimo(self):
        falas = [c["body"] for c in self.api.comentarios]
        return [f for f in falas if not f.startswith(historico_paradas.MARCA)][-1]


class Escolha(Diagnostico):
    def test_issue_sem_commit_e_diagnosticada_uma_vez_so(self):
        self.parar_em(da_pr=False)
        self.assertEqual((7, "55:1"), self.escolher())
        lidos = {nome.name: nome.read_text(encoding="utf-8") for nome in (self.pasta / "dossie").iterdir()}
        self.assertEqual("# Pedido\n\nFaça\n", lidos["pedido.md"])
        self.assertEqual("", lidos["mudanca.diff"])
        self.assertEqual(laudo.ULTIMAS_LETRAS, len(lidos["log.txt"]))
        self.assertTrue(lidos["log.txt"].endswith("fim do log"))
        self.assertEqual(1, len(list(recibo.lidos(self.api.comentarios))))
        self.assertIsNone(self.escolher())

    def test_pr_leva_os_achados_e_a_mudanca(self):
        self.parar_em(da_pr=True)
        with mock.patch.object(
            self.api,
            "pedir",
            lambda *a, _p=self.api.pedir: _p(*a) | dict(title="PR", body=None) if a[1] == "pulls/7" else _p(*a),
        ):
            self.assertEqual((7, "55:1"), self.escolher())
        self.assertEqual(
            f"# PR\n\n\n\nachado em {HEAD}\n", (self.pasta / "dossie/pedido.md").read_text(encoding="utf-8")
        )
        self.assertEqual("diferença", (self.pasta / "dossie/mudanca.diff").read_text(encoding="utf-8"))

    def test_recusa_da_atualizacao_sem_log_de_falha_chega_ao_diagnostico(self):
        recusa = "A atualização automática parou: o agente não pode gravar o conflito em `.claude/x.json`."
        self.parar_em(da_pr=False)
        falas = (("alguem", recusa.replace("x.json", "falso")), (recibo.BOT, "outra fala"), (recibo.BOT, recusa))
        for numero, (autor, corpo) in enumerate(falas):
            self.api.comentarios.insert(0, dict(body=corpo, user={"login": autor}, id=numero))
        self.lida = self.lida._replace(log="\n")
        self.assertEqual((7, "55:1"), self.escolher())
        self.assertEqual(recusa, (self.pasta / "dossie/log.txt").read_text(encoding="utf-8"))

    def test_nao_diagnostica_outra_causa_nem_bloqueio_novo_nem_sem_vaga(self):
        self.achado = d.Diagnostico(d.CONFLITO, "conflito", "x")
        self.parar_em(da_pr=False)
        self.assertIsNone(self.escolher())
        self.achado = SEM
        self.parar_em(da_pr=False)
        self.usadas = 20
        self.assertIsNone(self.escolher())
        self.usadas = 19
        self.api.eventos.append(self.api.marcado(AGORA.replace(hour=6), numero=101))
        self.assertIsNone(self.escolher())

    def test_pedido_de_quem_nao_escreve_no_repo_nao_vai_ao_modelo(self):
        self.parar_em(da_pr=False)
        with mock.patch.object(entrada, "ler_issue", lambda *a: None):
            self.assertIsNone(self.escolher())
        self.assertNotIn(laudo.PEDIDO, self.ultimo())

    def test_retomada_impedida_nao_pede_outro_diagnostico(self):
        self.parar_em(da_pr=False)
        self.assertEqual((7, "55:1"), self.escolher())
        with mock.patch.object(destravar, "impedimento", lambda *a: "há outra PR"):
            self.aplicar(RETOMAR)
        self.assertIn("há outra PR", self.ultimo())
        self.assertNotIn(laudo.PEDIDO, self.ultimo())
        self.assertIsNone(self.escolher())

    def test_pedido_de_outra_execucao_nao_conta(self):
        self.parar_em(da_pr=False)
        self.escolher()
        self.assertTrue(laudo.ja_pedido(self.api.comentarios, "55:1"))
        for outra in ("54:1", "56:1"):
            self.assertFalse(laudo.ja_pedido(self.api.comentarios, outra))

    def test_parada_ilegivel_nao_impede_a_seguinte(self):
        self.parar_em(da_pr=False)
        itens = [{"number": 3}, {"number": 5}, {"number": 7}]
        erros = {3: ValueError("log ilegível"), 5: None, 7: "55:1"}

        def pedir(_contexto, numero, _com_vaga):
            if isinstance(erros[numero], Exception):
                raise erros[numero]
            return erros[numero]

        with (
            mock.patch.object(self.api, "pedir", lambda *a: itens),
            mock.patch.object(laudo, "pedir_diagnostico", pedir),
            redirect_stdout(io.StringIO()) as dito,
        ):
            self.assertEqual((7, "55:1"), self.escolher())
        self.assertIn("#3 não foi lida", dito.getvalue())

    def test_dossie_antigo_e_substituido(self):
        self.parar_em(da_pr=False)
        self.escolher()
        self.parar_em(da_pr=False)
        self.assertEqual((7, "55:1"), self.escolher())

    def test_limites_do_pedido_ao_modelo(self):
        self.assertEqual(30000, laudo.ULTIMAS_LETRAS)
        self.assertEqual(1, tentativas.POR_PR[d.SEM_COMMIT])


class Aplicacao(Diagnostico):
    def test_retomar_leva_a_instrucao_e_so_acontece_uma_vez(self):
        for da_pr, etiqueta, head in ((False, fila.ESPERA, ""), (True, "agent:implement", HEAD)):
            with self.subTest(da_pr=da_pr):
                self.parar_em(da_pr)
                self.aplicar(RETOMAR)
                self.assertEqual([etiqueta], self.api.marcas)
                self.assertEqual({"55"}, recibo.perdoadas(self.api, 7))
                texto = laudo.instrucao(7, head, self.api.comentarios)
                self.assertTrue(texto.endswith("\n\nMude `a.py`.\n"), texto)
                for outro in (NOVO, "0" * 40, "f" * 40):
                    self.assertEqual("", laudo.instrucao(7, outro, self.api.comentarios))
                self.parar_de_novo()
                self.assertEqual("", laudo.instrucao(7, head, self.api.comentarios))

    def parar_de_novo(self):
        self.api.marcas, self.api.execucao["id"] = [estado.ATIVA], 56
        antes = len(self.api.comentarios)
        self.falhar()
        self.assertIn("reproduz a falha repetida", self.ultimo())
        self.assertEqual([estado.ATIVA], self.api.marcas)
        self.assertGreater(len(self.api.comentarios), antes)

    def test_impedimento_vence_a_nova_tentativa(self):
        self.parar_em(da_pr=False)
        self.fila = "desligada"
        with mock.patch.object(destravar, "impedimento", lambda *a: "há outra PR"):
            self.aplicar(RETOMAR)
        self.parou("há outra PR")

    def test_pergunta_vai_ao_dono_com_uma_recomendacao(self):
        for da_pr in (False, True):
            with self.subTest(da_pr=da_pr):
                self.parar_em(da_pr)
                self.aplicar(PESSOA)
                self.assertEqual([estado.PESSOA], self.api.marcas)
                self.assertIn("- Quem resolve: dono\n", self.ultimo())
                self.assertIn("(dinheiro) Pode gastar? Recomendo: Não gastar.", self.ultimo())

    def com_o_corpo(self, corpo):
        pedir = self.api.pedir

        def com_corpo(metodo, rota, *resto):
            lido = pedir(metodo, rota, *resto)
            return lido | {"body": corpo} if (metodo, rota) == ("GET", "issues/7") else lido

        return mock.patch.object(self.api, "pedir", com_corpo)

    def test_resolvido_por_commit_fora_do_onde_fica_parado(self):
        self.parar_em(da_pr=False)
        recusa = mock.Mock(side_effect=resolvido.Falta("o commit não altera o arquivo"))
        with self.com_o_corpo("PR: x\nOnde: scripts/a.py:3\n"), mock.patch.object(resolvido, "mexe_no_onde", recusa):
            self.aplicar(RESOLVIDO, {"prova": "Já resolvido na main."})
        recusa.assert_called_once_with("a" * 40, ["scripts/a.py"])
        self.parou("Não encerro como resolvido: o commit não altera o arquivo.")

    def test_resolvido_so_sai_da_parada_com_a_prova_conferida(self):
        self.parar_em(da_pr=False)
        with self.com_o_corpo(None), mock.patch.object(resolvido, "mexe_no_onde") as conferencia:
            self.aplicar(RESOLVIDO, {"prova": "Já resolvido na main."})
        conferencia.assert_called_once_with("a" * 40, [])
        self.assertEqual([], self.api.marcas)
        self.assertIn("Já resolvido na main.", self.ultimo())
        self.assertEqual("open", self.api.estado)
        for da_pr, conferido, motivo in (
            (False, {"falta": "o teste não passa"}, "o teste não passa"),
            (True, {"prova": "x"}, "isto é uma PR"),
        ):
            with self.subTest(motivo):
                self.parar_em(da_pr)
                self.aplicar(RESOLVIDO, conferido)
                self.parou(f"Não encerro como resolvido: {motivo}.")

    def test_parar_e_laudo_ruim_ficam_com_o_chief_sem_novo_diagnostico(self):
        for dito, trecho in ((PARAR, "- Próxima ação: Mude `a.py`."), (None, "O diagnóstico não terminou")):
            with self.subTest(trecho):
                self.parar_em(da_pr=False)
                self.aplicar(dito)
                self.parou(trecho)
                self.assertNotIn("Não encerro", self.ultimo())
                self.assertIsNone(self.escolher())

    def test_estado_que_mudou_durante_o_diagnostico_nao_recebe_nada(self):
        def solta():
            self.api.marcas = []

        def fecha():
            self.api.estado = "closed"

        def avanca():
            self.api.head = NOVO

        for mudar, execucao in (
            (solta, "55:1"),
            (fecha, "55:1"),
            (avanca, "55:1"),
            (lambda: None, "54:1"),
            (lambda: None, "56:1"),
        ):
            self.parar_em(da_pr=True)
            mudar()
            antes = len(self.api.escritas)
            self.aplicar(RETOMAR, execucao=execucao)
            self.assertEqual(antes, len(self.api.escritas))


class Comando(Diagnostico):
    def test_sem_a_chave_ligada_o_comando_nao_faz_nada(self):
        for valor in ("", "comenta", "zzz"):
            with self.subTest(valor):
                feito = subprocess.run(
                    [sys.executable, "-m", "scripts.fabrica.laudo", "escolher"],
                    env={"PATH": os.environ["PATH"], "FABRICA_DESTRAVA": valor},
                    capture_output=True,
                    text=True,
                    check=True,
                )
                self.assertEqual("desligado\n", feito.stdout)


class Leitura(Diagnostico):
    def ler(self, dito):
        arquivo = self.pasta / "laudo.json"
        arquivo.write_text(json.dumps(dito), encoding="utf-8")
        return laudo.ler_laudo(arquivo)

    def test_aceita_as_quatro_decisoes(self):
        for dito in (RETOMAR, PARAR, PESSOA, RESOLVIDO):
            self.assertEqual(dito, self.ler(dito))

    def test_recusa_o_que_saiu_do_formato(self):
        ruins = [
            [],
            {},
            PESSOA | {"area": "técnica"},
            PESSOA | {"pergunta": "Um? Dois?"},
            PESSOA | {"pergunta": "Pode gastar."},
            RETOMAR | PERGUNTA,
        ]
        ruins += [RETOMAR | {"destino": "mesclar"}, RETOMAR | {"causa": " "}, RETOMAR | {"causa": 3}]
        ruins += [{c: v for c, v in RESOLVIDO.items() if c != "teste"}, RETOMAR | {"causa": "x" * 5000}]
        for dito in ruins:
            with self.subTest(str(dito)[:60]):
                self.assertIsNone(self.ler(dito))
        self.assertIsNone(laudo.ler_laudo(self.pasta / "falta.json"))

    def test_so_confere_prova_de_quem_diz_resolvido(self):
        with mock.patch.object(resolvido, "conferir", lambda dita, repo: f"{dita} em {repo}"):
            self.assertEqual(
                {"prova": f"{'a' * 40} scripts.fabrica.test_x em dono/repo"}, laudo.conferir(RESOLVIDO, "dono/repo")
            )
            self.assertEqual([{}, {}], [laudo.conferir(None, "r"), laudo.conferir(PARAR, "r")])
        with mock.patch.object(resolvido, "conferir", side_effect=resolvido.Falta("não passa")):
            self.assertEqual({"falta": "não passa"}, laudo.conferir(RESOLVIDO, "r"))


class Comandos(Diagnostico):
    def rodar(self, comando, **ambiente):
        with mock.patch.object(laudo, "Cliente", lambda _: self.api), redirect_stdout(io.StringIO()) as saida:
            laudo.main(comando, dict(FABRICA_FILA="ligada", FABRICA_TETO="20", MUTACAO_PAT="x", GH_REPO="r") | ambiente)
        return saida.getvalue()

    def test_do_pedido_a_instrucao_pelos_comandos_do_fluxo(self):
        self.parar_em(da_pr=False)
        saida, ticket = self.pasta / "saida", self.pasta / "ticket.md"
        with mock.patch.object(d, "ler", lambda *a: self.lida):
            self.rodar("escolher", FABRICA_DESTRAVA="ligada", GITHUB_OUTPUT=str(saida))
        self.assertEqual("numero=7\nexecucao=55:1\n", saida.read_text(encoding="utf-8"))
        (self.pasta / "laudo.json").write_text(json.dumps(RETOMAR), encoding="utf-8")
        arquivos = dict(LAUDO=str(self.pasta / "laudo.json"), CONFERIDO=str(self.pasta / "conferido.json"))
        self.rodar("conferir", FABRICA_DESTRAVA="ligada", **arquivos)
        self.assertEqual("{}", (self.pasta / "conferido.json").read_text(encoding="utf-8"))
        with mock.patch.object(destravar, "retomar") as retomada:
            self.rodar("aplicar", FABRICA_DESTRAVA="ligada", NUMERO="7", EXECUCAO="55:1", **arquivos)
        retomada.assert_called_once()
        ticket.write_text("# Pedido\n", encoding="utf-8")
        self.rodar("anexar", NUMERO="7", ARQUIVO=str(ticket))
        self.assertRegex(
            ticket.read_text(encoding="utf-8"), r"(?s)^# Pedido\n\n## Instrução do diagnóstico\n.*Mude `a\.py`\.\n$"
        )

    def test_desligado_ou_em_ensaio_nao_chama_o_modelo_nem_escreve(self):
        self.parar_em(da_pr=False)
        antes = len(self.api.escritas)
        for modo in ("", "desligada", "comenta"):
            for comando in ("escolher", "conferir", "aplicar"):
                self.assertEqual("desligado\n", self.rodar(comando, FABRICA_DESTRAVA=modo))
        self.assertEqual(antes, len(self.api.escritas))


if __name__ == "__main__":
    main()
