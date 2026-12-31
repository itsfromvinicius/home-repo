import json
import os

from scripts.test_crew import minutes_ago, utc_minutes_ago
from scripts.test_crew_fila import FilaCase

GB = 1024


class Cenario(FilaCase):
    def leitura(self, carga, memoria_mb, ha=0):
        self.recursos()
        caminho = os.path.join(self.state, "_recursos-pc.json")
        with open(caminho, encoding="utf-8") as f:
            leitura = json.load(f)
        leitura.update(
            cpu=dict(carga_5m=carga),
            memoria=dict(livre_mb=memoria_mb),
            at=utc_minutes_ago(ha),
        )
        with open(caminho, "w", encoding="utf-8") as f:
            json.dump(leitura, f)

    def abertos_na_rodada(self, carga, memoria_mb, na_fila=5, recentes=0):
        self.recursos(folga=False, motivo="memória")
        for i in range(na_fila):
            self.spawn("job%d" % i)
        for i in range(recentes):
            self.add_worker(name="novo%d" % i, pane="w4:p%d" % (i + 1), started=minutes_ago(0.5))
        self.leitura(carga, memoria_mb)
        self.crew.module("crew_fila").rodada()
        return len([n for n in self.abertos() if n.startswith("t-job")])


class FilaEmParalelo(Cenario):
    def test_carga_baixa_e_memoria_livre_abrem_tres_na_mesma_rodada(self):
        self.assertEqual(self.abertos_na_rodada(11.9, 7 * GB), 3)

    def test_carga_no_limite_de_12_volta_ao_respiro(self):
        self.assertEqual(self.abertos_na_rodada(12.0, 7 * GB), 1)

    def test_entre_12_e_16_abre_uma_e_o_respiro_segura_as_outras(self):
        self.assertEqual(self.abertos_na_rodada(14.0, 7 * GB), 1)

    def test_entre_12_e_16_com_recem_aberta_espera(self):
        self.assertEqual(self.abertos_na_rodada(14.0, 7 * GB, recentes=1), 0)

    def test_carga_de_16_ainda_abre_uma(self):
        self.assertEqual(self.abertos_na_rodada(16.0, 7 * GB), 1)

    def test_carga_acima_de_16_espera(self):
        self.assertEqual(self.abertos_na_rodada(16.1, 7 * GB), 0)
        self.assertIn("carga alta", self.fila()[0]["espera"])

    def test_memoria_de_6_gb_exatos_nao_basta(self):
        self.assertEqual(self.abertos_na_rodada(5.0, 6 * GB), 1)

    def test_memoria_acima_de_6_gb_basta(self):
        self.assertEqual(self.abertos_na_rodada(5.0, 6 * GB + 1), 3)

    def test_o_teto_de_tres_conta_as_recem_abertas(self):
        self.assertEqual(self.abertos_na_rodada(5.0, 7 * GB, recentes=1), 2)

    def test_com_tres_recem_abertas_a_fila_espera(self):
        self.assertEqual(self.abertos_na_rodada(5.0, 7 * GB, recentes=3), 0)

    def test_leitura_velha_segura_quem_abriu_depois_dela(self):
        fila = self.crew.module("crew_fila")
        self.add_worker(name="novo", started=minutes_ago(4))
        self.leitura(14.0, 7 * GB)
        self.assertIsNone(fila.motivo_da_maquina("local", "implement"))
        self.leitura(14.0, 7 * GB, ha=5)
        self.assertIn("respiro: novo", fila.motivo_da_maquina("local", "implement"))

    def test_com_leitura_fresca_o_respiro_acaba_em_1_min_cheio(self):
        fila = self.crew.module("crew_fila")
        self.leitura(14.0, 7 * GB)
        self.crew.minutes_since = lambda quando: 0 if quando != "abriu" else self.passou
        self.crew.workers = lambda: [dict(name="novo", host=None, started="abriu")]
        self.passou = 0.99
        self.assertIn("há menos de 1 min", fila.motivo_da_maquina("local", "implement"))
        self.passou = 1
        self.assertIsNone(fila.motivo_da_maquina("local", "implement"))

    def test_o_motivo_do_respiro_arredonda_os_minutos_para_cima(self):
        fila = self.crew.module("crew_fila")
        self.leitura(14.0, 7 * GB)
        self.crew.minutes_since = lambda quando: 5.2 if quando != "abriu" else 4
        self.crew.workers = lambda: [dict(name="novo", host=None, started="abriu")]
        self.assertIn("há menos de 6 min", fila.motivo_da_maquina("local", "implement"))

    def test_sem_leitura_nenhuma_o_respiro_continua_de_3_min(self):
        fila = self.crew.module("crew_fila")
        self.add_worker(name="novo", started=minutes_ago(2))
        self.recursos(minutos=11)
        self.assertIn("respiro: novo", fila.motivo_da_maquina("local", "implement"))
        self.leitura(14.0, 7 * GB)
        self.assertIsNone(fila.motivo_da_maquina("local", "implement"))

    def test_sem_leitura_aos_3_min_cheios_o_respiro_acabou(self):
        fila = self.crew.module("crew_fila")
        self.crew.minutes_since = lambda quando: 3
        self.crew.workers = lambda: [dict(name="novo", host=None, started="abriu")]
        self.assertEqual(fila.recem_abertos(fila.lugar_de(None), fila.respiro(None)), [])

    def test_o_respiro_so_conta_quem_abriu_na_mesma_maquina(self):
        fila = self.crew.module("crew_fila")
        self.crew.minutes_since = lambda quando: 0
        self.crew.workers = lambda: [dict(name=host, host=host, started="abriu") for host in ("a1", "m1", "z1")]
        self.assertEqual(fila.recem_abertos("m1", 1), ["m1"])

    def test_sem_leitura_de_carga_vale_o_respiro(self):
        self.recursos(folga=False, motivo="memória")
        for i in range(3):
            self.spawn("job%d" % i)
        self.recursos()
        self.crew.module("crew_fila").rodada()
        self.assertEqual(self.abertos(), ["t-job0"])


class TarefasDeLeitura(FilaCase):
    def vps(self, carga, livre_mb, disco=30):
        recursos = self.crew.module("crew_recursos")
        recursos.aqui = lambda: "vps"
        medida = dict(nucleos=8, carga_5m=carga, livre_mb=livre_mb, disco_livre_gb=disco)
        leitura = recursos.montar("vps", medida, recursos.ler_arquivo("vps"), [])
        self.crew.write_text(recursos.arquivo("vps"), json.dumps(leitura))

    def test_a_fila_abre_research_e_plan_juntas_com_3_5_gb_mesmo_sem_folga_de_processador(
        self,
    ):
        self.vps(20, 3583)
        for tipo in ("research", "plan"):
            self.assertIn("memória:", self.spawn(tipo, type=tipo)["espera"])
        self.vps(20, 3584)
        self.assertEqual(self.fila(andar=True), [])
        self.assertEqual(sorted(self.abertos()), ["t-plan", "t-research"])

    def test_leitura_nao_espera_o_respiro(self):
        self.vps(10, 4 * GB)
        self.add_worker(name="novo", started=minutes_ago(0.5))
        for tipo in ("research", "plan"):
            self.assertNotIn("queued", self.spawn(type=tipo, dry_run=True))

    def test_mesmo_com_carga_baixa_precisa_de_memoria_livre_medida(self):
        self.assertIn("memória", self.spawn(type="plan", dry_run=True)["espera"])
        self.vps(1, 3583)
        self.assertIn("memória:", self.spawn(type="research", dry_run=True)["espera"])

    def test_o_disco_ainda_segura_a_leitura_mesmo_com_carga_alta(self):
        self.vps(20, 7 * GB, disco=9)
        self.assertIn("disco:", self.spawn(type="plan", dry_run=True)["espera"])

    def test_implement_fix_e_prototype_ainda_esperam_carga_e_respiro(self):
        fila = self.crew.module("crew_fila")
        self.add_worker(name="novo", started=minutes_ago(0.5))
        for carga, motivo in ((14, "respiro:"), (20, "carga alta")):
            self.vps(carga, 7 * GB)
            for tipo in ("implement", "fix", "prototype"):
                self.assertIn(motivo, fila.motivo_da_maquina("local", tipo))

    def test_um_fix_com_tipo_research_nao_e_so_leitura(self):
        self.vps(20, 7 * GB)
        self.crew.module("crew_uma_revisao").gravar_livro({"dono/test#5": {"etapa": "review"}})
        feito = self.spawn(
            type="research",
            etapa="fix",
            pr="https://github.com/dono/test/pull/5",
            dry_run=True,
        )
        self.assertIn("carga alta", feito["espera"])


class RevisaoEMergeNaoEsperamPelaCarga(Cenario):
    def abertos_do_tipo(self, tipo, carga, recentes=0):
        self.recursos(folga=False, motivo="memória")
        for i in range(3):
            self.spawn("job%d" % i, type=tipo)
        for i in range(recentes):
            self.add_worker(name="novo%d" % i, pane="w4:p%d" % (i + 1), started=minutes_ago(0.5))
        self.leitura(carga, 7 * GB)
        self.crew.module("crew_fila").rodada()
        return len([n for n in self.abertos() if n.startswith("t-job")])

    def test_com_carga_acima_de_16_review_e_merge_abrem(self):
        self.assertEqual(self.abertos_do_tipo("review", 20.0), 3)

    def test_o_respiro_nao_segura_merge(self):
        self.assertEqual(self.abertos_do_tipo("merge", 10.0, recentes=3), 3)

    def test_implement_com_a_mesma_carga_continua_esperando(self):
        self.assertEqual(self.abertos_do_tipo("implement", 20.0), 0)
        self.assertIn("carga alta", self.fila()[0]["espera"])

    def test_mutante_sem_prioridade_e_pego(self):
        fila = self.crew.module("crew_fila")
        self.addCleanup(setattr, fila, "COM_PRIORIDADE", fila.COM_PRIORIDADE)
        fila.COM_PRIORIDADE = ()
        self.assertNotEqual(self.abertos_do_tipo("review", 20.0), 3)


class MutantesDaFilaEmParalelo(Cenario):
    def mutar(self, nome, valor):
        fila = self.crew.module("crew_fila")
        antigo = getattr(fila, nome)
        setattr(fila, nome, valor)
        self.addCleanup(setattr, fila, nome, antigo)

    def test_mutante_carga_livre_maior_e_pego(self):
        self.mutar("CARGA_LIVRE", 12.1)
        self.assertNotEqual(self.abertos_na_rodada(12.0, 7 * GB), 1)

    def test_mutante_carga_livre_menor_e_pego(self):
        self.mutar("CARGA_LIVRE", 11.0)
        self.assertNotEqual(self.abertos_na_rodada(11.9, 7 * GB), 3)

    def test_mutante_carga_maxima_maior_e_pego(self):
        self.mutar("CARGA_MAXIMA", 17.0)
        self.assertNotEqual(self.abertos_na_rodada(16.1, 7 * GB), 0)

    def test_mutante_carga_maxima_menor_e_pego(self):
        self.mutar("CARGA_MAXIMA", 15.0)
        self.assertNotEqual(self.abertos_na_rodada(16.0, 7 * GB), 1)

    def test_mutante_memoria_menor_e_pego(self):
        self.mutar("MEMORIA_LIVRE_PARALELA_MB", 5 * GB)
        self.assertNotEqual(self.abertos_na_rodada(5.0, 6 * GB), 1)

    def test_mutante_memoria_maior_e_pego(self):
        self.mutar("MEMORIA_LIVRE_PARALELA_MB", 7 * GB)
        self.assertNotEqual(self.abertos_na_rodada(5.0, 6 * GB + 1), 3)

    def test_mutante_teto_de_paralelo_e_pego(self):
        self.mutar("ABERTAS_EM_PARALELO", 4)
        self.assertNotEqual(self.abertos_na_rodada(5.0, 7 * GB), 3)
