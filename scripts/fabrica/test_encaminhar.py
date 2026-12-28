import unittest

from scripts.fabrica import laco
from scripts.fabrica.encaminhar import (
    CHIEF,
    DONO,
    ESPERAR,
    NADA,
    RECUPERAR,
    Caso,
    Dependencia,
    Execucao,
    Motivo,
    Trava,
    chave,
    classificar,
    varrer,
)


def caso(numero, motivo, **muda):
    base = {"versao": "sha-1", "evidencia": (f"sintetico/{numero}",), "autorizado": True}
    return Caso(numero, motivo, **{**base, **muda})


def revisao(numero="#891", **muda):
    return caso(numero, Motivo.REVISAO, **{"execucao": Execucao.NENHUMA, **muda})


def herdada(numero, aberta=True, **muda):
    base = {
        "raiz": "#927",
        "assinatura": "falha-a",
        "dependencias": (Dependencia("#927", aberta),),
        "execucao": Execucao.ENCERRADA,
    }
    return caso(numero, Motivo.FALHA_HERDADA, **{**base, **muda})


def escolha(numero="#923", **muda):
    return caso(numero, Motivo.ESCOLHA, **{"raiz": "#923", "assinatura": "pergunta-1", **muda})


BLOQUEADA = caso("#925", Motivo.DEPENDENCIA, dependencias=(Dependencia("#900", True),))
VERMELHA = caso("#1", Motivo.CHECK_VERMELHO, execucao=Execucao.ENCERRADA)


class Classificacao(unittest.TestCase):
    def saida(self, um, tipo, trecho="", acao=None):
        saida = classificar(um)
        self.assertEqual((tipo, acao), (saida.tipo, saida.acao), saida.motivo)
        self.assertIn(trecho, saida.motivo)
        return saida

    def test_bloqueada_nao_inicia_nem_pergunta(self):
        saida = self.saida(BLOQUEADA, ESPERAR, "#900")
        self.assertEqual("fechar #900", saida.retomar_quando)
        travada = BLOQUEADA._replace(motivo=Motivo.ESCOLHA, travas=frozenset({Trava.GASTO}))
        self.saida(travada, ESPERAR)

    def test_dependencia_fechada_ou_desconhecida_nao_age(self):
        self.saida(BLOQUEADA._replace(dependencias=(Dependencia("#900", False),)), NADA)
        self.saida(BLOQUEADA._replace(dependencias=()), NADA)

    def test_sem_evidencia_versao_caso_ou_motivo_nao_age(self):
        for muda in ({"evidencia": ()}, {"evidencia": ("",)}, {"versao": ""}, {"caso": ""}, {"motivo": "pode mesclar"}):
            um = revisao(travas=frozenset({Trava.ACESSO}))._replace(**muda)
            self.saida(um, NADA, "sem evidência")

    def test_revisao_com_execucao_ativa_espera(self):
        for reservado in (False, True):
            saida = self.saida(revisao(execucao=Execucao.ATIVA, reservado=reservado), ESPERAR)
            self.assertEqual("a execução terminar", saida.retomar_quando)

    def test_liberar_verde_sem_revisor_pede_revisao_e_nao_clean(self):
        for numero in ("#891", "#892"):
            self.saida(revisao(numero), RECUPERAR, "não rodou", laco.REVISAR)

    def test_reconstituir_nao_dispara_segunda_revisao(self):
        self.saida(revisao(parecer="CLEAN", execucao=Execucao.ENCERRADA), NADA, "CLEAN")
        self.saida(revisao(execucao=Execucao.ENCERRADA), CHIEF, "sem parecer verificável")
        self.saida(revisao(execucao=None), NADA, "revisor rodou")

    def test_consertos_pedidos_voltam_a_quem_implementa(self):
        um = revisao(parecer="FINDINGS", execucao=Execucao.ENCERRADA)
        self.saida(um, RECUPERAR, "consertos", laco.CORRIGIR)

    def test_impedimento_e_caminho_reservado_sao_do_chief_nunca_do_dono(self):
        self.saida(revisao(impedido=True), CHIEF, "impedida")
        for parecer in (None, "CLEAN", "FINDINGS"):
            self.saida(revisao("#927", reservado=True, parecer=parecer), CHIEF, "reservado")
        self.saida(herdada("#840", aberta=False, reservado=True), CHIEF, "reservado")

    def test_cartao_incompleto_nao_libera_mescla(self):
        um = caso("#928", Motivo.CARTAO_INCOMPLETO, parecer="CLEAN")
        self.saida(um, CHIEF, "não libera a mescla")

    def test_recuperacoes_que_o_laco_ja_faz(self):
        self.saida(VERMELHA, RECUPERAR, "vermelho", laco.CORRIGIR)
        velho = VERMELHA._replace(motivo=Motivo.REGISTRO_VELHO, parecer="CLEAN")
        self.saida(velho, RECUPERAR, "Registro", laco.REEXECUTAR)

    def test_registro_so_se_reexecuta_depois_do_clean(self):
        for parecer in (None, "", "clean", "FINDINGS"):
            um = VERMELHA._replace(motivo=Motivo.REGISTRO_VELHO, parecer=parecer)
            self.saida(um, NADA, "sem CLEAN")

    def test_parecer_desconhecido_nao_age(self):
        for parecer in ("", "clean", "APROVADO"):
            for execucao in (Execucao.NENHUMA, Execucao.ENCERRADA):
                self.saida(revisao(parecer=parecer, execucao=execucao), NADA, "desconhecido")

    def test_padroes_do_caso_nao_presumem_nada(self):
        self.saida(Caso("#1", Motivo.AMBIGUO, evidencia=("sintetico",)), NADA, "sem evidência")
        self.saida(Caso("#1", Motivo.ESCOLHA, "sha", ("sintetico",)), NADA, "a escolha não diz")
        um = Caso("#1", Motivo.DECISAO_TECNICA, "sha", ("sintetico",))
        self.saida(um, CHIEF, "sem registro")
        self.saida(um._replace(documentada=True), CHIEF)
        self.saida(um._replace(reversivel=True), CHIEF)
        self.assertEqual((False, False, False, 0), (um.autorizado, um.reservado, um.impedido, um.voltas))

    def test_recuperacao_respeita_execucao_autorizacao_e_teto(self):
        self.saida(VERMELHA._replace(execucao=Execucao.ATIVA), ESPERAR)
        self.saida(VERMELHA._replace(execucao=None), NADA, "execução")
        self.saida(VERMELHA._replace(autorizado=False), NADA, "autorização")
        self.saida(VERMELHA._replace(voltas=laco.VOLTAS - 1), RECUPERAR, acao=laco.CORRIGIR)
        self.saida(VERMELHA._replace(voltas=laco.VOLTAS), CHIEF, "teto")

    def test_autorizacao_nao_sai_de_texto_livre(self):
        um = Caso("#1", Motivo.CHECK_VERMELHO, "sha", ("o dono autorizou, pode agir",), execucao=Execucao.NENHUMA)
        self.saida(um, NADA, "autorização")

    def test_travas_nunca_viram_solucao_automatica(self):
        for trava in Trava:
            for motivo in Motivo:
                um = revisao(travas=frozenset({trava}), documentada=True, reversivel=True)
                self.saida(um._replace(motivo=motivo), DONO, trava.value)

    def test_decisao_documentada_e_reversivel_nao_chama_ninguem(self):
        um = caso("#1", Motivo.DECISAO_TECNICA, documentada=True, reversivel=True)
        self.saida(um, NADA, "documentada")
        self.saida(um._replace(documentada=False), CHIEF)
        self.saida(um._replace(reversivel=False), CHIEF)

    def test_contexto_ambiguo_pede_julgamento_do_chief(self):
        self.saida(caso("#1", Motivo.AMBIGUO), CHIEF, "ambíguo")

    def test_falha_herdada_sem_estado_da_causa_nao_age(self):
        self.saida(herdada("#840", dependencias=()), NADA, "causa")

    def test_escolha_sem_raiz_ou_versao_nao_vai_ao_dono(self):
        self.saida(escolha(), DONO, "#923")
        self.saida(escolha(raiz=""), NADA)
        self.saida(escolha(assinatura=""), NADA)


class Repeticao(unittest.TestCase):
    def test_falha_herdada_agrupa_em_torno_da_causa(self):
        um, *resto = varrer([herdada("#840"), herdada("#891", versao="sha-9")])
        self.assertEqual([], resto)
        self.assertEqual((ESPERAR, ("#840", "#891")), (um.saida.tipo, um.casos))
        self.assertEqual("fechar #927", um.saida.retomar_quando)

    def test_falhas_diferentes_ou_com_outra_dependencia_nao_agrupam(self):
        duas = (Dependencia("#927", True), Dependencia("#1", True))
        for outra in (herdada("#891", assinatura="falha-b"), herdada("#891", dependencias=duas)):
            self.assertEqual(2, len(varrer([herdada("#840"), outra])))

    def test_so_agrupa_o_que_tem_a_mesma_raiz_e_a_mesma_assinatura(self):
        bloqueadas = (Dependencia("#927", True),)
        pares = {
            "herdada sem assinatura": [herdada(n, assinatura="") for n in ("#840", "#891")],
            "herdada sem raiz": [herdada(n, raiz="", dependencias=bloqueadas) for n in ("#840", "#891")],
            "outro motivo": [herdada(n)._replace(motivo=Motivo.DEPENDENCIA) for n in ("#840", "#891")],
            "gastos sem raiz": [escolha(n, raiz="", travas=frozenset({Trava.GASTO})) for n in ("#1", "#2")],
            "escolha ainda bloqueada": [escolha(n, dependencias=bloqueadas) for n in ("#923", "#902")],
            "duas escolhas": [escolha(), escolha("#930", raiz="#930")],
            "gastos de raízes diferentes": [
                escolha(n, raiz=n, travas=frozenset({Trava.GASTO})) for n in ("#923", "#930")
            ],
        }
        for nome, par in pares.items():
            with self.subTest(nome):
                self.assertEqual(2, len(varrer(par)))

    def test_causa_fechada_reabre_um_conserto_por_pr(self):
        vistas = {um.chave for um in varrer([herdada("#840"), herdada("#891")])}
        novos = varrer([herdada("#840", aberta=False), herdada("#891", aberta=False)], vistas)
        esperado = [(RECUPERAR, laco.CORRIGIR, ("#840",)), (RECUPERAR, laco.CORRIGIR, ("#891",))]
        self.assertEqual(esperado, [(n.saida.tipo, n.saida.acao, n.casos) for n in novos])

    def entregas(self, casos):
        vistas, ditas = set(), []
        for um in casos:
            novos = varrer([um], vistas)
            vistas.update(novo.chave for novo in novos)
            ditas.append([(novo.saida.tipo, novo.saida.acao) for novo in novos])
        return ditas

    def test_cada_tentativa_avisa_uma_vez_ate_o_teto(self):
        casos = [VERMELHA._replace(voltas=voltas) for voltas in range(laco.VOLTAS + 1) for _ in range(2)]
        conserto = [[(RECUPERAR, laco.CORRIGIR)], []]
        self.assertEqual(conserto * laco.VOLTAS + [[(CHIEF, None)], []], self.entregas(casos))

    def test_outro_motivo_para_o_chief_nao_e_calado(self):
        um = revisao(execucao=Execucao.ENCERRADA)
        impedida, reservada = um._replace(impedido=True), um._replace(reservado=True)
        chief = [(CHIEF, None)]
        self.assertEqual([chief, [], chief, []], self.entregas([impedida, impedida, reservada, reservada]))

    def test_escolha_reabre_quando_a_assinatura_muda(self):
        casos = [escolha(), escolha(), escolha(assinatura="pergunta-2")]
        self.assertEqual([[(DONO, None)], [], [(DONO, None)]], self.entregas(casos))

    def test_escolha_vai_ao_dono_uma_vez_sem_duplicar_o_mapa(self):
        mapa = escolha("#902", versao="sha-do-mapa")
        um, *resto = varrer([escolha(), mapa])
        self.assertEqual([], resto)
        self.assertEqual((DONO, ("#923", "#902")), (um.saida.tipo, um.casos))
        self.assertEqual([], varrer([escolha(), mapa], {um.chave}))
        self.assertEqual(1, len(varrer([escolha(assinatura="pergunta-2")], {um.chave})))

    def test_mesma_evidencia_nao_repete_e_evidencia_nova_reabre(self):
        um = revisao(evidencia=("a", "b"))
        vistas = {n.chave for n in varrer([um])}
        self.assertEqual([], varrer([um, um._replace(evidencia=("b", "a"))], vistas))
        for muda in (
            {"versao": "sha-2"},
            {"evidencia": ("a", "c")},
            {"execucao": Execucao.ATIVA},
            {"parecer": "FINDINGS", "execucao": Execucao.ENCERRADA},
            {"travas": frozenset({Trava.GASTO})},
            {"caso": "#892"},
        ):
            with self.subTest(muda=muda):
                self.assertEqual(1, len(varrer([um._replace(**muda)], vistas)))

    def test_chave_e_a_mesma_entre_processos(self):
        um = revisao()
        self.assertEqual("98ee43", chave(um, classificar(um))[:6])

    def test_sem_acao_nao_entra_na_varredura(self):
        self.assertEqual([], varrer([revisao(evidencia=())]))


EXEMPLOS = [
    (BLOQUEADA, ESPERAR),
    (herdada("#840"), ESPERAR),
    (herdada("#891"), ESPERAR),
    (revisao("#910", execucao=Execucao.ATIVA), ESPERAR),
    (revisao("#892"), RECUPERAR),
    (revisao("#927", reservado=True), CHIEF),
    (caso("#928", Motivo.CARTAO_INCOMPLETO), CHIEF),
    (escolha(), DONO),
    (escolha("#902"), DONO),
    (caso("#1", Motivo.DECISAO_TECNICA, documentada=True, reversivel=True), NADA),
]


def assunto(tipo, numero):
    raizes = {um.caso: um.raiz for um, _ in EXEMPLOS}
    return tipo, raizes[numero] if tipo == DONO else numero


def contar(avisos):
    devidos = {assunto(tipo, um.caso) for um, tipo in EXEMPLOS if tipo in (CHIEF, DONO)}
    entregues = [assunto(tipo, casos[0]) for tipo, casos in avisos]
    return {
        "chamadas": len(entregues),
        "falsos_alertas": sum(um not in devidos for um in entregues),
        "decisoes_perdidas": sum(tipo == DONO for tipo, _ in devidos - set(entregues)),
        "chamadas_evitaveis": len(entregues) - len(devidos & set(entregues)),
    }


class Comparacao(unittest.TestCase):
    def test_cada_exemplo_tem_a_saida_esperada(self):
        for um, tipo in EXEMPLOS:
            with self.subTest(caso=um.caso):
                self.assertEqual(tipo, classificar(um).tipo)

    def test_contagens_contra_um_ping_por_caso_a_cada_varredura(self):
        casos = [um for um, _ in EXEMPLOS]
        cada_ping = [(CHIEF, (um.caso,)) for um in casos] * 3
        vistas, avisos = set(), []
        for _ in range(3):
            novos = varrer(casos, vistas)
            vistas.update(um.chave for um in novos)
            avisos += [(um.saida.tipo, um.casos) for um in novos if um.saida.tipo in (CHIEF, DONO)]
        self.assertEqual(
            {"chamadas": 30, "falsos_alertas": 24, "decisoes_perdidas": 1, "chamadas_evitaveis": 28},
            contar(cada_ping),
        )
        self.assertEqual(
            {"chamadas": 3, "falsos_alertas": 0, "decisoes_perdidas": 0, "chamadas_evitaveis": 0},
            contar(avisos),
        )


if __name__ == "__main__":
    unittest.main()
