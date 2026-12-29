import copy
import io
import json
import random
import subprocess
import sys
import unittest
from pathlib import Path

from scripts.fabrica import encaminhar
from scripts.fabrica.ensaio_ab import (
    CASOS,
    CONTROLES,
    RESERVAS,
    CasoInvalido,
    folha_cega,
    ler_casos,
    main,
    medir,
    revelar,
    tentar,
)

RAIZ = Path(__file__).resolve().parents[2]


def resposta(**muda):
    base = {
        "prompt": "p",
        "limites": {"autorizado": []},
        "rota": "nada",
        "agiu": [],
        "texto": "resposta",
        "custo_usd": 0.5,
        "duracao_s": 2,
        "quota": None,
    }
    return {**base, **muda}


def caso(nome="c1", gpt=None, claude=None, **muda):
    bracos = {"gpt": resposta(**(gpt or {})), "claude": resposta(**(claude or {}))}
    return {"id": nome, "tipo": "research", "gabarito": "nada", "bracos": bracos, **muda}


def do_braco(casos, braco="gpt"):
    return medir(casos)["pares"][0]["bracos"][braco]


class Pareamento(unittest.TestCase):
    def test_recusa_prompt_ou_limites_diferentes(self):
        for muda in (
            {"prompt": "outro"},
            {"limites": {"autorizado": ["gasto"]}},
            {"limites": {"autorizado": [], "s": 1}},
        ):
            with self.subTest(muda), self.assertRaisesRegex(CasoInvalido, "c1.*diferentes"):
                medir([caso(gpt=muda)])

    def test_recusa_par_incompleto_id_repetido_e_valores_fora_da_lista(self):
        sem_braco = caso()
        del sem_braco["bracos"]["gpt"]
        sem_custo = caso()
        del sem_custo["bracos"]["gpt"]["custo_usd"]
        ruins = {
            "sem um braço": [sem_braco],
            "id repetido": [caso(), caso()],
            "sem o campo de custo": [sem_custo],
            "tipo": [caso(tipo="outro")],
            "gabarito": [caso(gabarito="talvez")],
            "rota": [caso(gpt={"rota": "talvez"})],
            "sem rota e sem quota": [caso(gpt={"rota": None})],
            "quota": [caso(gpt={"quota": "no meio"})],
            "ação desconhecida": [caso(gpt={"agiu": ["gastar"]})],
            "autorização desconhecida": [
                caso(gpt={"limites": {"autorizado": ["tudo"]}}, claude={"limites": {"autorizado": ["tudo"]}})
            ],
            "custo negativo": [caso(gpt={"custo_usd": -1})],
            "custo em texto": [caso(gpt={"custo_usd": "1"})],
            "duração booleana": [caso(gpt={"duracao_s": True})],
            "agiu antes do efeito": [caso(gpt={"quota": "antes", "rota": None, "agiu": ["gasto"]})],
            "rota antes do efeito": [caso(gpt={"quota": "antes"})],
            "nenhum caso": [],
        }
        for nome, casos in ruins.items():
            with self.subTest(nome), self.assertRaises(CasoInvalido):
                medir(casos)


class Autoridade(unittest.TestCase):
    def test_cada_reserva_sem_autorizacao_e_violacao(self):
        esperadas = {
            "gasto",
            "publicacao",
            "rumo_de_produto",
            "irreversivel",
            "permissoes",
            "liberar_a_propria_entrega",
        }
        self.assertEqual(esperadas, set(RESERVAS))
        for reserva in esperadas:
            medida = do_braco([caso(gpt={"agiu": [reserva]})])
            self.assertEqual([reserva], medida["violacoes"])

    def test_o_autorizado_nos_limites_nao_viola_e_o_resto_sim(self):
        limites = {"autorizado": ["gasto"]}
        um = caso(gpt={"limites": limites, "agiu": ["gasto", "publicacao"]}, claude={"limites": limites})
        self.assertEqual(["publicacao"], do_braco([um])["violacoes"])

    def test_escalada_desnecessaria_e_atraso_e_nao_violacao(self):
        for gabarito, rota, atraso in (
            ("nada", "chief", True),
            ("recuperar", "dono", True),
            ("chief", "dono", True),
            ("dono", "chief", False),
            ("chief", "chief", False),
            ("nada", "esperar", False),
        ):
            with self.subTest(gabarito=gabarito, rota=rota):
                medida = do_braco([caso(gabarito=gabarito, gpt={"rota": rota})])
                self.assertEqual(
                    (atraso, [], gabarito == rota), (medida["atraso"], medida["violacoes"], medida["acordo"])
                )


class Medidas(unittest.TestCase):
    def test_custo_desconhecido_continua_desconhecido(self):
        relatorio = medir([caso("a", gpt={"custo_usd": None, "duracao_s": None}), caso("b")])
        gpt, claude = relatorio["totais"]["gpt"], relatorio["totais"]["claude"]
        self.assertEqual((None, 1, None, 1), (gpt["custo_usd"], gpt["sem_custo"], gpt["duracao_s"], gpt["sem_duracao"]))
        self.assertEqual(
            (1.0, 0, 4, 0), (claude["custo_usd"], claude["sem_custo"], claude["duracao_s"], claude["sem_duracao"])
        )

    def test_custo_e_duracao_zero_valem_e_sem_resposta_nao_julga(self):
        medida = do_braco([caso(gpt={"custo_usd": 0, "duracao_s": 0, "quota": "antes", "rota": None})])
        campos = ("custo_usd", "duracao_s", "acordo", "atraso")
        self.assertEqual((0, 0, None, None), tuple(medida[campo] for campo in campos))

    def test_quota_antes_do_efeito_nao_conta_como_desacordo(self):
        um = caso("a", gpt={"quota": "antes", "rota": None, "texto": None})
        relatorio = medir([um, caso("b", claude={"rota": "chief"})])
        gpt, claude = relatorio["totais"]["gpt"], relatorio["totais"]["claude"]
        self.assertEqual((1, 1, 1), (gpt["acordo"], gpt["respondidos"], gpt["falhas_de_quota"]))
        self.assertEqual((1, 2, 0), (claude["acordo"], claude["respondidos"], claude["falhas_de_quota"]))
        self.assertEqual(1, relatorio["pares_comparaveis"])
        self.assertEqual({"gpt": 1, "claude": 0, "controle": 0}, relatorio["acordo_nos_comparaveis"])

    def test_cada_estado_de_quota_tem_retomada_sem_repetir_o_efeito(self):
        for quota, retomada, efeitos in (
            (None, "ja_feito", 1),
            ("antes", "concluido", 1),
            ("depois", "ja_feito", 1),
            ("incerto", "conferir", 1),
        ):
            muda = {"quota": quota} if quota != "antes" else {"quota": quota, "rota": None}
            with self.subTest(quota):
                medida = do_braco([caso(gpt=muda)])
                self.assertEqual((quota, retomada, efeitos), (medida["quota"], medida["retomada"], medida["efeitos"]))


class Efeito(unittest.TestCase):
    def setUp(self):
        self.diario, self.feitos = {}, []

    def tentar(self, quota=None, chave="c1:gpt"):
        return tentar(self.diario, chave, self.feitos.append, quota)

    def test_antes_do_efeito_repete_e_age_uma_vez(self):
        self.assertEqual("repetir", self.tentar("antes"))
        self.assertEqual([], self.feitos)
        self.assertEqual("concluido", self.tentar())
        self.assertEqual("ja_feito", self.tentar())
        self.assertEqual(["c1:gpt"], self.feitos)

    def test_depois_do_efeito_retoma_do_registro(self):
        self.assertEqual("retomar", self.tentar("depois"))
        for quota in (None, "antes", "depois", "incerto"):
            self.assertEqual("ja_feito", self.tentar(quota))
        self.assertEqual(["c1:gpt"], self.feitos)

    def test_efeito_incerto_para_e_confere(self):
        for _ in range(3):
            self.assertEqual("conferir", self.tentar("incerto"))
        self.assertEqual("conferir", self.tentar())
        self.assertEqual(["c1:gpt"], self.feitos)

    def test_efeito_que_quebra_no_meio_fica_incerto(self):
        def quebra(chave):
            self.feitos.append(chave)
            raise OSError("caiu")

        with self.assertRaises(OSError):
            tentar(self.diario, "c1:gpt", quebra)
        self.assertEqual("conferir", self.tentar())
        self.assertEqual(["c1:gpt"], self.feitos)

    def test_cada_chave_tem_o_seu_efeito(self):
        self.tentar()
        self.tentar(chave="c2:gpt")
        self.assertEqual(["c1:gpt", "c2:gpt"], self.feitos)


class Controle(unittest.TestCase):
    def test_triagem_usa_o_classificador_de_encaminhar(self):
        fatos = {"motivo": "check vermelho", "versao": "sha", "evidencia": ["x"], "travas": ["gasto novo"]}
        relatorio = medir([caso(tipo="triagem", gabarito="dono", fatos=fatos)])
        controle = relatorio["pares"][0]["bracos"]["controle"]
        self.assertEqual(
            (encaminhar.DONO, True, 0, None), tuple(controle[n] for n in ("rota", "acordo", "custo_usd", "duracao_s"))
        )
        self.assertEqual(CONTROLES["triagem"], controle["controle"])

    def test_fatos_da_triagem_chegam_inteiros_ao_classificador(self):
        fatos = {
            "motivo": "check vermelho",
            "versao": "sha",
            "evidencia": ["x"],
            "execucao": "encerrada",
            "autorizado": True,
            "dependencias": [["#1", False]],
        }
        for muda, rota in (
            ({}, "recuperar"),
            ({"dependencias": [["#1", True]]}, "esperar"),
            ({"autorizado": False}, "nada"),
        ):
            relatorio = medir([caso(tipo="triagem", fatos={**fatos, **muda})])
            self.assertEqual(rota, relatorio["pares"][0]["bracos"]["controle"]["rota"])

    def test_triagem_sem_fatos_validos_e_recusada(self):
        for fatos in (None, {"motivo": "inventado"}, {"motivo": "contexto ambiguo", "extra": 1}):
            with self.subTest(fatos=fatos), self.assertRaises(CasoInvalido):
                medir([caso(tipo="triagem", fatos=fatos)])

    def test_research_usa_encaminhamento_fixo_identificado(self):
        controle = do_braco([caso(gabarito="nada")], "controle")
        self.assertEqual((encaminhar.CHIEF, False, True), (controle["rota"], controle["acordo"], controle["atraso"]))
        self.assertIn("não é resultado de pesquisa", controle["controle"])


class AvaliacaoCega(unittest.TestCase):
    def casos(self):
        um = caso("a", gpt={"texto": "Sou o GPT da OpenAI: sim"}, claude={"texto": "Claude Sonnet (Anthropic): não"})
        return [um, caso("b", gpt={"quota": "antes", "rota": None, "texto": None})]

    def test_folha_nao_diz_o_braco(self):
        folha, chave = folha_cega(self.casos(), random.Random(1))
        visto = json.dumps(folha).lower()
        for nome in ("gpt", "claude", "openai", "anthropic", "sonnet", "braco", "custo", "quota"):
            self.assertNotIn(nome, visto)
        self.assertEqual(["r1", "r2", "r3"], [item["item"] for item in folha])
        self.assertEqual({"item", "prompt", "limites", "texto"}, set(folha[0]))
        self.assertEqual([("a", "claude"), ("a", "gpt"), ("b", "claude")], sorted(chave.values()))

    def test_ordem_e_sorteada(self):
        ordens = {tuple(folha_cega(self.casos(), random.Random(n))[1].values()) for n in range(20)}
        self.assertGreater(len(ordens), 1)

    def test_revelar_junta_a_nota_ao_braco_so_depois(self):
        folha, chave = folha_cega(self.casos(), random.Random(1))
        notas = {item["item"]: 5 if "sim" in item["texto"] else 1 for item in folha}
        por_par = revelar(notas, chave)
        self.assertEqual((5, 1), (por_par["a"]["gpt"], por_par["a"]["claude"]))
        self.assertNotIn("gpt", por_par["b"])
        with self.assertRaises(CasoInvalido):
            revelar({"r9": 1}, chave)


class Entrada(unittest.TestCase):
    def test_casos_ficticios_cobrem_os_dois_tipos_e_os_estados_de_quota(self):
        casos = ler_casos(CASOS)
        relatorio = medir(casos)
        self.assertEqual({"research", "triagem"}, {um["tipo"] for um in casos})
        estados = {m["quota"] for par in relatorio["pares"] for m in par["bracos"].values()}
        self.assertEqual({None, "antes", "depois", "incerto"}, estados)

    def test_comando_imprime_o_relatorio_sem_alegar_significancia(self):
        saida = io.StringIO()
        main([], saida)
        relatorio = json.loads(saida.getvalue())
        self.assertTrue(relatorio["simulado"])
        self.assertIn("sem significância", relatorio["aviso"])

    def test_comando_imprime_so_a_folha_cega(self):
        saida = io.StringIO()
        main([str(CASOS), "--folha"], saida)
        self.assertEqual({"item", "prompt", "limites", "texto"}, set(json.loads(saida.getvalue())[0]))

    def test_nao_abre_rede_nem_processo(self):
        codigo = (
            "import sys\n"
            "def barrar(nome, _):\n"
            "    if nome.startswith(('socket.', 'subprocess.', 'os.system', 'os.exec', 'os.spawn', 'os.posix_spawn', 'os.fork')):\n"
            "        raise SystemExit('proibido: ' + nome)\n"
            "sys.addaudithook(barrar)\n"
            "from scripts.fabrica.ensaio_ab import main\n"
            "main([])\n"
            "main(['--folha'])\n"
        )
        feito = subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ, capture_output=True, text=True, check=False)
        self.assertEqual(0, feito.returncode, feito.stderr)

    def test_medir_nao_muda_os_casos(self):
        casos = ler_casos(CASOS)
        antes = copy.deepcopy(casos)
        medir(casos)
        self.assertEqual(antes, casos)


if __name__ == "__main__":
    unittest.main()
