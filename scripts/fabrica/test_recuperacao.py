import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Barrier, Lock

from scripts.fabrica import laco
from scripts.fabrica import recuperacao as rec

ALVO = ("repo", 1050)
ESTADO = laco.Estado(
    frozenset({"agent:loop"}),
    {**dict.fromkeys(laco.DO_CODIGO, laco.VERDE), laco.REGISTRO: laco.VERMELHO},
    laco.LIMPO,
    registros_velhos=({"details_url": "https://github.com/org/repo/actions/runs/42/job/15"},),
)
ANTES = rec.Leitura(
    ALVO,
    ESTADO,
    (),
    "abc",
    "v1",
    "abc",
    "v1",
    42,
    1,
    10,
    "abc",
    11,
    rec.Causa.AGUARDAVA_PARECER,
    True,
    True,
    True,
)


class Falso:
    def __init__(self, leitura=ANTES):
        self.leitura = leitura
        self.lock = Lock()
        self.marcas = set()
        self.envios = []
        self.incerto = False
        self.mudar = None

    def ler(self, alvo):
        return self.leitura

    @contextmanager
    def reservar(self, alvo):
        obteve = self.lock.acquire(False)
        try:
            if self.mudar:
                self.leitura = self.mudar
            yield obteve
        finally:
            if obteve:
                self.lock.release()

    def marcar(self, alvo, run, tentativa):
        chave = alvo, run, tentativa
        if chave in self.marcas:
            return False
        self.marcas.add(chave)
        return True

    def reexecutar(self, run):
        self.envios.append(run)
        if self.incerto:
            raise TimeoutError
        return True


class Replay(unittest.TestCase):
    def test_evento_perdido_varredura_e_evento_atrasado(self):
        api = Falso()
        self.assertEqual(rec.retomar(ALVO, api), "solicitada")
        self.assertEqual(rec.retomar(ALVO, api), "aguardar confirmação")
        self.assertEqual(api.envios, [42])
        api.leitura = ANTES._replace(estado=ESTADO._replace(checks=dict.fromkeys(ESTADO.checks, laco.VERDE)))
        self.assertFalse(rec.decidir(api.leitura).repetir)

    def test_concorrencia(self):
        api = Falso()
        barreira = Barrier(2)

        def entrar(_):
            barreira.wait(timeout=3)
            return rec.retomar(ALVO, api)

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(list(pool.map(entrar, range(2))).count("solicitada"), 1)
        with api.reservar(ALVO):
            self.assertEqual(rec.retomar(ALVO, api), "ocupada")
        self.assertEqual(api.envios, [42])

    def test_timeout_depois_do_efeito(self):
        api = Falso()
        api.incerto = True
        self.assertEqual(rec.retomar(ALVO, api), "efeito incerto")
        api.leitura = ANTES._replace(aprovacao=12)
        self.assertEqual(rec.retomar(ALVO, api), "aguardar confirmação")
        self.assertEqual(api.envios, [42])

    def test_reler_mesmo_se_a_nova_tentativa_tambem_for_elegivel(self):
        for campo in ("head", "versao_corpo", "tentativa", "estado"):
            api = Falso()
            valor = {
                "tentativa": 2,
                "estado": ESTADO._replace(falta_no_registro="cartão inválido"),
            }
            api.mudar = ANTES._replace(**{campo: valor.get(campo, "outra")})
            self.assertEqual(rec.retomar(ALVO, api), "leitura mudou")
            self.assertFalse(api.marcas)

    def test_recusas(self):
        mudancas = [
            {"prova_ok": False},
            {"privacidade_ok": False},
            {"aberta": False},
            {"clean_head": "outro"},
            {"registro_head": "outro"},
            {"registro_corpo": "v2"},
            {"fim": 11},
            {"tentativa": 3},
            {"run": 4},
            {"execucoes": ({"status": "queued"},)},
        ]
        for estado in (
            {"falta_no_registro": "cartão inválido #1042"},
            {"preso": "reservado #1053"},
            {"veredito": None},
            {"risco_ou_porta": "porta"},
            {"consertos": 3},
            {"etiquetas": ESTADO.etiquetas | laco.OCUPADA},
            {"etiquetas": frozenset()},
            {"checks": {**ESTADO.checks, "Freios": laco.VERMELHO}},
        ):
            mudancas.append({"estado": ESTADO._replace(**estado)})
        for troca in mudancas:
            with self.subTest(troca=troca):
                api = Falso(ANTES._replace(**troca))
                rec.retomar(ALVO, api)
                self.assertFalse(api.marcas)
                self.assertFalse(api.envios)

    def test_outros_motivos_nao_autorizam_repetir(self):
        for causa in set(rec.Causa) - {rec.Causa.AGUARDAVA_PARECER}:
            self.assertEqual(rec.decidir(ANTES._replace(causa=causa)), rec.Decisao(causa.value))
