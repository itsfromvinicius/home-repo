import contextlib
import copy
import functools
import io
import itertools
import json
import unittest
from unittest import mock

from scripts.fabrica import conserto, entrada, laco, passo
from scripts.fabrica.test_passo import ACHADO, CORPO, FUSAO, HEAD, RAMO, VELHO, check, simulado
from scripts.fabrica.test_rigor import ARMA, DA_FABRICA, Protegida, com_sim, oficial
from scripts.freios import registro_texto
from scripts.freios.github_api import corpos_em_ordem

PR = "pulls/12"
DONO = {"login": "dono", "id": 1}
REVISAO, CONSERTO = "agent-review.yml", "agent-implement-pr.yml"
COMMITS = [VELHO, HEAD, "c" * 40]
TRABALHO = {"agent:review": REVISAO, "agent:implement": CONSERTO}


def rota_dos_checks(head):
    return f"commits/{head}/check-runs?per_page=100"


def rota_das_rodadas(fluxo):
    return f"actions/workflows/{fluxo}/runs?branch={RAMO}&event=pull_request&per_page=100&page=1"


def ao_desarmar(api, args):
    if args != ("pr", "merge", "12", "--disable-auto"):
        return api.gh(*args)
    api.recursos[PR]["auto_merge"] = None
    return api.efeitos.append(args)


class Calado(unittest.TestCase):
    def setUp(self):
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.enterContext(mock.patch.object(entrada, "permissao_por_id", return_value="write"))
        self.enterContext(mock.patch.object(passo, "merge_puro", return_value=False))
        self.enterContext(mock.patch("scripts.freios.achados.regra_desde", return_value="2025-01-01"))
        self.enterContext(mock.patch("scripts.freios.registro_da_pr.entrada_na_base", return_value="2025-01-01"))
        sem_acento = functools.cache(registro_texto.sem_caixa_nem_acento)
        self.enterContext(mock.patch.object(registro_texto, "sem_caixa_nem_acento", sem_acento))


class Mundo:
    def __init__(self, pareceres, repeticoes=1):
        self.pareceres = list(pareceres)
        self.fila = []
        self.entregues = []
        self.repeticoes = repeticoes
        self.erros = []
        self.api = simulado(revisoes=[])
        r = self.api.recursos
        r[PR].update(auto_merge=None, body=CORPO.replace(HEAD, VELHO), labels=[])
        r[PR]["head"]["sha"] = VELHO
        r[f"pulls?state=open&head=itsfromvinicius:{RAMO}&per_page=2"] = [r[PR]]
        r["pulls/12/files"] = [{"filename": "scripts/x.py"}]
        robo = {"name": "agent-factory[bot]", "email": "48294278+itsfromvinicius@users.noreply.github.com"}
        do_robo = {"sha": HEAD, "commit": {"author": robo, "committer": robo}}
        for de, ate in itertools.permutations(COMMITS, 2):
            r[f"compare/{de}...{ate}"] = {"status": "ahead", "total_commits": 1, "commits": [do_robo], "files": []}
        for ate in COMMITS:
            r[f"compare/main...{ate}"] = {"status": "ahead", "total_commits": 1, "commits": [do_robo], "files": []}
        r["issues/12/events"] = [{"event": "labeled", "label": {"name": "agent:review"}, "actor": DONO}]
        for fluxo in TRABALHO.values():
            r[rota_das_rodadas(fluxo)] = {"total_count": 0, "workflow_runs": []}
        self.chegar(VELHO, "opened")

    @property
    def pr(self):
        return self.api.recursos[PR]

    def etiquetas(self):
        return {item["name"] for item in self.pr["labels"]}

    def chegar(self, head, acao):
        rodando = [check(nome, None) | {"status": "in_progress"} for nome in (*laco.DO_CODIGO, laco.REGISTRO)]
        self.api.recursos[rota_dos_checks(head)] = {"check_runs": rodando}
        self.api.recursos[f"git/trees/{head}?recursive=1"] = {"truncated": False, "tree": []}
        self.fila.append({"ACAO": acao, "HEAD_SHA": head})

    def trabalhos(self):
        head = self.pr["head"]["sha"]
        verdes = all(um["conclusion"] for um in self.api.recursos[rota_dos_checks(head)]["check_runs"])
        pedidos = [TRABALHO[nome] for nome in self.etiquetas() if nome in TRABALHO]
        return pedidos + ([] if verdes else ["freios.yml"])

    def trabalhar(self, fluxo):
        head = self.pr["head"]["sha"]
        fim = "success"
        if fluxo == "freios.yml":
            for um in self.api.recursos[rota_dos_checks(head)]["check_runs"]:
                um.update(status="completed", conclusion="success")
        else:
            self.pr["labels"] = [item for item in self.pr["labels"] if TRABALHO.get(item["name"]) != fluxo]
            fim = self.revisar(head) if fluxo == REVISAO else self.consertar()
            rodadas = self.api.recursos[rota_das_rodadas(fluxo)]
            rodadas["workflow_runs"].append({"status": "completed", "conclusion": fim, "head_sha": head})
            rodadas["total_count"] += 1
        self.fila.append({"FLUXO": fluxo, "BRANCH": RAMO, "HEAD_SHA": head, "CONCLUSAO": fim})

    def revisar(self, head):
        parecer = self.pareceres.pop(0)
        if parecer == "falha":
            return "failure"
        numero = len(self.api.recursos["pulls/12/reviews"]) + 1
        self.api.recursos["pulls/12/reviews"].append(
            oficial(numero, head=head, achado=ACHADO if parecer == "achado" else "")
        )
        return "success"

    def consertar(self):
        head = COMMITS[COMMITS.index(self.pr["head"]["sha"]) + 1]
        self.pr["head"]["sha"] = head
        self.pr["body"] = CORPO.replace(HEAD, head)
        self.chegar(head, "synchronize")
        return "success"

    def entregar(self, evento):
        env = {"PR": 12, "LIGADA": "true", "ATOR": "dono", "ATOR_ID": "1", "ANTES": VELHO, "ETIQUETA": "", **evento}
        antes = len(self.api.efeitos)
        with mock.patch.object(passo, "exigir", self.escrever), mock.patch.object(passo, "Cliente") as cliente:
            cliente.return_value = self.api
            passo.main(env)
        pedidos = [feito[-1] for feito in self.api.efeitos[antes:] if "--add-label" in feito]
        if len(pedidos) > 1:
            self.erros.append(f"um evento pediu {pedidos}")

    def escrever(self, *args):
        if "--auto" in args and not self.pode_mesclar():
            self.erros.append("armou sem CLEAN no commit atual")
        ao_desarmar(self.api, args)

    def pode_mesclar(self):
        head = self.pr["head"]["sha"]
        do_commit = [um["body"] for um in self.api.recursos["pulls/12/reviews"] if um["commit_id"] == head]
        limpo = bool(do_commit) and all("Veredito: CLEAN" in corpo for corpo in do_commit)
        return limpo and not self.etiquetas() & laco.OCUPADA and "freios.yml" not in self.trabalhos()

    def proximos(self):
        for fluxo in self.trabalhos():
            yield Mundo.trabalhar, fluxo
        for evento in self.fila:
            yield Mundo.chega_uma_vez, evento
        for evento in self.entregues if self.repeticoes else ():
            yield Mundo.chega_de_novo, evento

    def chega_uma_vez(self, evento):
        self.fila.remove(evento)
        self.entregues.append(evento)
        self.entregar(evento)

    def chega_de_novo(self, evento):
        self.repeticoes -= 1
        self.entregar(evento)

    def parado(self):
        return not self.fila and not self.trabalhos()

    def retrato(self):
        r = {rota: valor for rota, valor in self.api.recursos.items() if not rota.endswith("/comments")}
        eventos = [sorted(map(str, lista)) for lista in (self.fila, self.entregues)]
        return json.dumps([r, eventos, self.repeticoes, self.pareceres], sort_keys=True)


def percorrer(mundo):
    vistos, pilha, finais = set(), [mundo], []
    while pilha:
        atual = pilha.pop()
        if atual.parado():
            finais.append(atual)
        for agir, alvo in list(atual.proximos()):
            novo = copy.deepcopy(atual)
            agir(novo, alvo)
            if novo.erros:
                return [novo], len(vistos)
            if (chave := novo.retrato()) not in vistos:
                vistos.add(chave)
                pilha.append(novo)
    return finais, len(vistos)


class Ciclo(Calado):
    def conferir(self, mundo, armada, etiquetas):
        finais, estados = percorrer(mundo)
        self.assertGreater(estados, 10)
        self.assertTrue(finais)
        for final in finais:
            self.assertEqual([], final.erros)
            self.assertEqual((armada, etiquetas), (bool(final.pr["auto_merge"]), final.etiquetas()))

    def test_limpa_de_primeira_arma_com_evento_repetido_atrasado_ou_fora_de_ordem(self):
        self.conferir(Mundo(["limpo"], repeticoes=2), True, set())

    def test_achado_conserto_e_limpa_arma_em_qualquer_ordem(self):
        self.conferir(Mundo(["achado", "limpo"]), True, set())

    def test_dois_pareceres_com_achado_param_no_teto_em_qualquer_ordem(self):
        self.conferir(Mundo(["achado", "achado"], repeticoes=0), False, set())

    def test_revisao_que_falha_para_sem_armar_em_qualquer_ordem(self):
        self.conferir(Mundo(["falha"], repeticoes=2), False, {"agent:blocked"})


def parecer(quem, head, com_achado):
    lido = oficial(2 if quem == "segundo" else 1, head=head, achado=ACHADO if com_achado else "")
    if quem == "chief":
        lido["body"] = lido["body"].replace("agent-review (execução 1)", "chief")
    return lido


def historias():
    def anda_para_a_frente(historia):
        return all((antes[1], depois[1]) != (HEAD, VELHO) for antes, depois in itertools.pairwise(historia))

    def todas(quem, tamanho):
        return itertools.product(itertools.product(quem, (VELHO, HEAD), (False, True)), repeat=tamanho)

    robos = ("primeiro", "segundo")
    sequencias = itertools.chain(todas((*robos, "chief"), 1), todas((*robos, "chief"), 2), todas(robos, 3))
    return list(filter(anda_para_a_frente, sequencias))


def autoriza(historia):
    robos = [um for um in historia if um[0] != "chief"]
    if not robos or robos[-1][1:] != (HEAD, False):
        return False
    achou = [quem for quem, _, com_achado in robos if com_achado]
    return robos[-1][0] not in achou and (HEAD, True) not in [um[1:] for um in historia]


class Pareceres(Calado):
    def armou(self, historia):
        api = Protegida(DA_FABRICA)
        api.revisoes = [*(parecer(*um) for um in historia), com_sim()]
        robos = [um for um in historia if um[0] != "chief"]
        api.execucoes[REVISAO] = ["success"] * len(robos)
        api.revisado = HEAD if any(um[1] == HEAD for um in robos) else None
        with mock.patch.object(passo, "exigir") as gh:
            passo.continuar(api, RAMO, REVISAO)
        return ARMA in [chamada.args for chamada in gh.call_args_list]

    def test_so_arma_com_a_ultima_revisao_independente_limpa_neste_commit(self):
        casos = historias()
        self.assertEqual(376, len(casos))
        self.assertEqual([], [um for um in casos if self.armou(um) != autoriza(um)])

    def test_conserto_conferido_nao_passa_por_cima_de_achado_em_nenhuma_ordem(self):
        grave = ACHADO.replace("Perigo: 3", "Perigo: 5").replace("Nota: 15", "Nota: 25")

        def lido(em_comentario, com_achado, com_sobra):
            um = oficial(achado=grave if com_achado else "")
            if com_sobra:
                um["body"] = um["body"].replace(f"Head: {HEAD}", f"Head: {HEAD} (ponta revisada)")
            if em_comentario:
                del um["commit_id"]
                um["created_at"] = um.pop("submitted_at")
            return um

        formas = list(itertools.product((False, True), repeat=3))
        passaram = 0
        for historia in itertools.chain.from_iterable(itertools.product(formas, repeat=n) for n in (1, 2, 3)):
            vale = conserto.parecer_de(corpos_em_ordem([lido(*um) for um in historia]), HEAD)
            for segunda in (False, True):
                if vale and conserto.falta(vale, conserto.Conserto({}, (), segunda=segunda)) is None:
                    passaram += 1
                    self.assertFalse(any(com_achado for _, com_achado, _ in historia), historia)
        self.assertTrue(passaram)


PARADA = [{"name": "needs-a-human"}]
PERGUNTA = CORPO.replace("two-way", "one-way")
NO_MEIO = {
    "parada": lambda r: r[PR].update(labels=PARADA),
    "armada e parada": lambda r: r[PR].update(labels=PARADA, auto_merge={"merge_method": "merge"}),
    "armada e pergunta": lambda r: r[PR].update(body=PERGUNTA, auto_merge={"merge_method": "merge"}),
    "armada e achado novo": lambda r: (
        r[PR].update(auto_merge={"merge_method": "merge"}),
        r["pulls/12/reviews"].append(oficial(2, achado=ACHADO)),
    ),
    "commit novo": lambda r: r[PR]["head"].update(sha=VELHO),
    "achado novo": lambda r: r["pulls/12/reviews"].append(oficial(2, achado=ACHADO)),
    "check vermelho": lambda r: r[rota_dos_checks(HEAD)]["check_runs"][0].update(conclusion="failure"),
}
FONTES = {
    "achado novo": "pulls/12/reviews",
    "armada e achado novo": "pulls/12/reviews",
    "check vermelho": rota_dos_checks(HEAD),
}


class NoMeio(Calado):
    def rodar(self, nome, vez):
        api = simulado()
        api.recursos[PR]["auto_merge"] = None
        api.recursos["issues/12/events"] = []
        for fluxo in TRABALHO.values():
            api.recursos[rota_das_rodadas(fluxo)] = {"total_count": 0, "workflow_runs": []}
        ler, lidas, erros = api._ler, [], []

        def ler_e_contar(rota):
            if len(lidas) == vez:
                NO_MEIO[nome](api.recursos)
            lidas.append(rota)
            return ler(rota)

        def escrever(*args):
            if args == FUSAO and FONTES.get(nome, PR) in lidas[vez:]:
                erros.append("armou depois de ler a mudança")
            ao_desarmar(api, args)

        recusa = contextlib.suppress(SystemExit) if nome == "commit novo" else contextlib.nullcontext()
        with recusa, mock.patch.object(api, "_ler", ler_e_contar), mock.patch.object(passo, "exigir", escrever):
            passo.automatico(api, 12, "synchronize", HEAD)
        if nome.startswith("armada") and FONTES.get(nome, PR) in lidas[vez:] and api.recursos[PR]["auto_merge"]:
            erros.append("viu a mudança e deixou o merge armado")
        return len(lidas) > vez, erros

    def test_mudanca_em_cada_leitura_nunca_deixa_armado_o_que_ja_foi_lido(self):
        for nome in NO_MEIO:
            vez, alcancou = 0, True
            while alcancou:
                with self.subTest(nome, vez=vez):
                    alcancou, erros = self.rodar(nome, vez)
                    self.assertEqual([], erros)
                vez += 1
            self.assertGreater(vez, 5)
