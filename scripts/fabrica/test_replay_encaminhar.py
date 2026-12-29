import math
import unittest
from pathlib import Path
from typing import NamedTuple

from scripts.fabrica import laco
from scripts.fabrica.encaminhar import (
    CHIEF,
    DONO,
    RECUPERAR,
    Caso,
    Execucao,
    Motivo,
    Trava,
    varrer,
)

FALHA = "leitura falhou"
VALIDADE = 3600
PRAZO = 600
NOTA = Path(__file__).parents[2] / "docs" / "fabrica.md"


class Politica(NamedTuple):
    intervalo: int
    confirmacoes: int = 1
    eventos: bool = False
    demora: int = 0
    validade: float = VALIDADE
    reservar: bool = True


ANTIGA = Politica(300, confirmacoes=2)
ATUAL = Politica(120, confirmacoes=2)
EVENTO = Politica(600, eventos=True)


class Entrega(NamedTuple):
    instante: int
    tipo: str
    acao: str
    chave: str
    casos: tuple
    versao: str


def estado(passos, instante):
    vistos = [fato for quando, fato in passos if quando <= instante]
    return vistos[-1] if vistos else None


def leituras(passos, politica, fim, perdidos):
    instantes = set(range(0, fim, politica.intervalo))
    if politica.eventos:
        instantes |= {quando + politica.demora for quando, _ in passos if quando not in perdidos}
    return sorted(instantes)


def achado(fato):
    for um in varrer([fato] if fato else []):
        if um.saida.tipo in (RECUPERAR, CHIEF, DONO):
            identidade = (fato.caso, fato.versao, fato.motivo, fato.travas, um.saida)
            return identidade, um
    return None, None


def replay(passos, politica, fim, perdidos=frozenset()):
    reservas, seguidas, anterior, entregas = {}, 0, None, []
    for instante in leituras(passos, politica, fim, perdidos):
        fato = estado(passos, instante)
        if fato == FALHA:
            continue
        identidade, um = achado(fato)
        seguidas = seguidas + 1 if identidade == anterior else 1
        anterior = identidade
        if um is None or seguidas < politica.confirmacoes:
            continue
        marca = identidade if politica.reservar else um.chave
        if instante < reservas.get(marca, 0):
            continue
        reservas[marca] = instante + (politica.validade if politica.reservar else math.inf)
        entregas.append(Entrega(instante, um.saida.tipo, um.saida.acao, um.chave, um.casos, fato.versao))
    return entregas


def caso(nome, motivo, **muda):
    base = {"versao": "sha-1", "evidencia": (f"sintetico/{nome}",), "autorizado": True}
    return Caso(nome, motivo, **{**base, "execucao": Execucao.NENHUMA, **muda})


def externa(nome="pr-externa", **muda):
    return caso(nome, Motivo.REVISAO, **{"reservado": True, **muda})


def vermelha(nome="pr-vermelha", **muda):
    return caso(nome, Motivo.CHECK_VERMELHO, **{"execucao": Execucao.ENCERRADA, **muda})


def decisao(nome="issue-decisao", **muda):
    return caso(nome, Motivo.ESCOLHA, **{"raiz": nome, "assinatura": "pergunta-1", **muda})


def cartao(nome="pr-cartao", **muda):
    return caso(nome, Motivo.CARTAO_INCOMPLETO, **muda)


MOLDES = (externa, vermelha, decisao, cartao)


class Bloco(NamedTuple):
    passos: tuple
    real: bool
    entrega_morre: bool = False


def populacao(reais=100, passageiros=40):
    blocos = []
    for n in range(reais):
        inicio = 60 + n * 397 % 7200
        fato = MOLDES[n % 4](f"real-{n}")
        passos = [(inicio, fato)]
        if n % 5 == 0:
            passos.append((inicio + 900, fato._replace(evidencia=("evento-repetido",))))
        blocos.append(Bloco(tuple(passos), True, entrega_morre=n % 10 == 3))
    for n in range(passageiros):
        inicio = 90 + n * 271 % 7200
        passos = ((inicio, cartao(f"passageiro-{n}")), (inicio + 90, None))
        blocos.append(Bloco(passos, False))
    return blocos


def eventos_perdidos(passos, ordem, perda):
    return frozenset(quando for i, (quando, _) in enumerate(passos) if (ordem * 37 + i * 53 + 11) % 100 < perda)


def medir(politica, perda=0):
    esperas, interrupcoes, repetidas, sem_reserva, orfaos = [], 0, 0, 0, 0
    for ordem, bloco in enumerate(populacao()):
        perdidos = eventos_perdidos(bloco.passos, ordem, perda)
        inicio = bloco.passos[0][0]
        fim = inicio + VALIDADE
        entregas = replay(bloco.passos, politica, fim, perdidos)
        soltas = replay(bloco.passos, politica._replace(reservar=False), fim, perdidos)
        interrupcoes += sum(um.tipo in (CHIEF, DONO) for um in entregas)
        repetidas += max(0, sum(um.tipo == RECUPERAR for um in entregas) - 1)
        sem_reserva += max(0, sum(um.tipo == RECUPERAR for um in soltas) - 1)
        if bloco.real:
            vivas = entregas[1:] if bloco.entrega_morre else entregas
            esperas.append(entregas[0].instante - inicio)
            orfaos += not any(um.instante <= inicio + PRAZO for um in vivas)
    return {
        "media": f"{sum(esperas) / len(esperas) / 60:.1f}".replace(".", ","),
        "pior": f"{max(esperas) / 60:.1f}".replace(".", ","),
        "interrupcoes": interrupcoes,
        "repetidas": repetidas,
        "sem_reserva": sem_reserva,
        "orfaos": orfaos,
    }


LINHAS = (
    ("2 leituras, 5 min", ANTIGA, 0),
    ("2 leituras, 2 min", ATUAL, 0),
    ("evento, perda 0%", EVENTO, 0),
    ("evento, perda 10%", EVENTO, 10),
    ("evento, perda 50%", EVENTO, 50),
    ("evento, perda 100%", EVENTO, 100),
    ("evento, perda 10%, demora 2 min", EVENTO._replace(demora=120), 10),
    ("evento, perda 10%, volta 30 min", EVENTO._replace(intervalo=1800), 10),
)

TABELA = (
    "| 2 leituras, 5 min | 7,5 | 10,0 | 75 | 0/5 | 10 |",
    "| 2 leituras, 2 min | 3,0 | 4,0 | 75 | 0/5 | 10 |",
    "| evento, perda 0% | 0,0 | 0,0 | 115 | 0/5 | 10 |",
    "| evento, perda 10% | 0,5 | 8,8 | 113 | 0/5 | 10 |",
    "| evento, perda 50% | 2,4 | 9,4 | 97 | 0/5 | 10 |",
    "| evento, perda 100% | 5,1 | 10,0 | 82 | 0/5 | 10 |",
    "| evento, perda 10%, demora 2 min | 2,1 | 8,8 | 82 | 0/5 | 10 |",
    "| evento, perda 10%, volta 30 min | 1,0 | 17,2 | 112 | 0/5 | 14 |",
)


def linha(nome, politica, perda):
    m = medir(politica, perda)
    return (
        f"| {nome} | {m['media']} | {m['pior']} | {m['interrupcoes']} "
        f"| {m['repetidas']}/{m['sem_reserva']} | {m['orfaos']} |"
    )


class Comparacao(unittest.TestCase):
    def test_tabela_da_nota_sai_do_replay(self):
        self.assertEqual(TABELA, tuple(linha(*um) for um in LINHAS))
        nota = NOTA.read_text(encoding="utf-8")
        for um in TABELA:
            self.assertIn(um, nota)

    def test_replay_e_deterministico(self):
        self.assertEqual(medir(EVENTO, 50), medir(EVENTO, 50))

    def test_sem_validade_a_entrega_morta_fica_sem_responsavel(self):
        passos = ((0, externa()),)
        for politica in (ATUAL, EVENTO):
            with self.subTest(politica=politica):
                eterna = politica._replace(validade=math.inf)
                self.assertEqual(1, len(replay(passos, eterna, 3 * VALIDADE)))
                primeira, segunda, _ = replay(passos, politica, 3 * VALIDADE)
                self.assertEqual(VALIDADE, segunda.instante - primeira.instante)


class Cenarios(unittest.TestCase):
    def saidas(self, passos, politica=EVENTO, fim=1800):
        return [(um.instante, um.tipo, um.acao) for um in replay(passos, politica, fim)]

    def test_repeticao_em_19_s_da_1026_nao_pede_de_novo_e_bloqueio_novo_passa(self):
        antes = externa("#1026", versao="3b560a46", evidencia=("needs-a-human",))
        assumiu = antes._replace(evidencia=("equipe:externa",), execucao=Execucao.ATIVA)
        voltou = antes._replace(evidencia=("equipe:externa", "needs-a-human"))
        passos = ((0, antes), (684, assumiu), (703, voltou))
        self.assertEqual([(0, CHIEF, None)], self.saidas(passos))
        self.assertEqual([0, 703], [um[0] for um in self.saidas(passos, EVENTO._replace(reservar=False))])
        veto = voltou._replace(travas=frozenset({Trava.ACESSO}))
        self.assertEqual([(0, CHIEF, None), (900, DONO, None)], self.saidas((*passos, (900, veto))))
        impedida = voltou._replace(impedido=True)
        self.assertEqual([0, 900], [um[0] for um in self.saidas((*passos, (900, impedida)))])

    def test_reserva_vale_por_caso_e_por_versao(self):
        um = externa()
        passos = ((0, um), (30, um._replace(versao="sha-2")), (60, um._replace(caso="outra", versao="sha-2")))
        self.assertEqual([0, 30, 60], [um[0] for um in self.saidas(passos)])
        volta = (*passos[:2], (60, um))
        self.assertEqual([0, 30], [um[0] for um in self.saidas(volta)])

    def test_veto_persistente_avisa_o_dono_uma_vez_por_validade(self):
        veto = vermelha(travas=frozenset({Trava.GASTO}))
        passos = ((0, veto), (19, veto._replace(evidencia=("outro-evento",))))
        for politica in (ANTIGA, ATUAL, EVENTO):
            with self.subTest(politica=politica):
                saidas = self.saidas(passos, politica, 2 * VALIDADE)
                self.assertEqual([(DONO, None)] * 2, [um[1:] for um in saidas])

    def test_falha_de_leitura_nao_entrega_nem_solta_a_reserva(self):
        passos = ((0, FALHA), (700, externa()), (800, FALHA), (1900, externa()))
        self.assertEqual([(700, CHIEF, None)], self.saidas(passos, fim=2400))
        self.assertEqual([], self.saidas(((0, FALHA),)))

    def test_falha_entre_duas_leituras_adia_a_confirmacao(self):
        passos = ((0, externa()), (100, FALHA), (500, externa()))
        self.assertEqual([(600, CHIEF, None)], self.saidas(passos, ANTIGA))

    def test_revisao_externa_autorizada_so_se_pede_uma_vez(self):
        um = externa(reservado=False)
        passos = ((0, um), (900, um._replace(evidencia=("outro-evento",))))
        self.assertEqual([(0, RECUPERAR, laco.REVISAR)], self.saidas(passos))

    def test_registro_aguarda_o_parecer_e_so_chama_se_a_revisao_acaba_sem_ele(self):
        registro = caso("pr-registro", Motivo.REGISTRO_VELHO)
        rodando = caso("pr-registro", Motivo.REVISAO, execucao=Execucao.ATIVA)
        sem_parecer = rodando._replace(execucao=Execucao.ENCERRADA)
        passos = ((0, registro), (100, rodando), (900, sem_parecer))
        self.assertEqual([(900, CHIEF, None)], self.saidas(passos))
        clean = registro._replace(parecer=laco.LIMPO)
        self.assertEqual([(0, RECUPERAR, laco.REEXECUTAR)], self.saidas(((0, clean),)))

    def test_cartao_inconsistente_vai_ao_chief_e_decisao_real_ao_dono(self):
        self.assertEqual([(0, CHIEF, None)], self.saidas(((0, cartao(parecer="CLEAN")),)))
        self.assertEqual([(0, DONO, None)], self.saidas(((0, decisao()),)))

    def test_suspeita_de_dado_privado_vai_ao_chief_sem_trecho_e_sem_acao(self):
        trecho = "trecho-inventado-que-nao-pode-sair"
        um = caso("pr-privada", Motivo.AMBIGUO, evidencia=(trecho,), parecer="CLEAN")
        (entrega,) = replay(((0, um),), EVENTO, 1800)
        self.assertEqual((CHIEF, None, ("pr-privada",)), (entrega.tipo, entrega.acao, entrega.casos))
        self.assertNotIn(trecho, repr(entrega))


if __name__ == "__main__":
    unittest.main()
