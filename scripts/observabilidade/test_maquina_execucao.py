import shlex
from pathlib import Path
from unittest.mock import patch

from scripts import historico_recursos as recursos
from scripts.observabilidade import fontes
from scripts.test_crew_metricas import Base, linha, utc


def sessao(host, minuto=30):
    return [
        linha("session", minuto, id="s"),
        linha("message", minuto, id="r", message=dict(role="assistant")),
        linha("custom", minuto, customType="crew-execucao", data=dict(resposta="r", maquina=host)),
    ]


class Execucao(Base):
    def fechar(self, *arquivos):
        self.sessao(self.worker("a", started=utc(60)), *arquivos)
        with patch.object(self.crew, "now", return_value=utc(10)):
            self.close("a")
        [m] = self.gravadas()
        abertura = dict(at=utc(55), kind="spawned", host="pc")
        [evento] = fontes.tentativa(bytes(32), m, [abertura], {})
        return m["maquina"], evento

    def test_retomada_na_mesma_maquina_e_janela_semiaberta(self):
        host, evento = self.fechar(sessao("mac", 60), sessao("mac"))
        self.assertEqual("mac", host)
        hist = recursos.Historico(Path(self.tmp) / "historico", bytes(32))

        def amostra(host, minuto):
            return dict(
                maquina=recursos.opaco(bytes(32), "maquina", host),
                utc=fontes.utc(utc(minuto)),
                estado="ok",
                metricas=dict(ram_total_bytes=20, ram_livre_bytes=5),
            )

        with patch.object(
            hist, "ler", return_value=[amostra("mac", 60), amostra("mac", 10), amostra("mac", 61), amostra("pc", 20)]
        ):
            [intervalo] = hist.intervalos([evento])
        self.assertEqual(1, intervalo["metricas"]["amostras"])
        self.assertIsNone(intervalo["metricas"]["ram_tarefa_bytes"])

    def test_mudanca_nao_atribui_tudo_ao_ultimo_ou_ao_spawn(self):
        host, evento = self.fechar(sessao("pc", 50), sessao("vps"))
        self.assertIsNone(host)
        self.assertIsNone(evento["maquina"])
        self.assertEqual([], recursos.janelas([evento]))

    def test_resposta_sem_marca_nao_herda_a_da_retomada(self):
        host, evento = self.fechar(sessao("mac", 50)[:-1], sessao("mac"))
        self.assertIsNone(host)
        self.assertIsNone(evento["maquina"])

    def test_marca_de_outra_resposta(self):
        dados = sessao("mac")
        dados[-1] = dados[-1].replace('"r"', '"outra"')
        self.assertIsNone(self.fechar(dados)[0])

    def test_resposta_no_fim_exclusivo(self):
        self.assertIsNone(self.fechar(sessao("pc", 10))[0])

    def test_marca_no_fim_exclusivo(self):
        self.assertIsNone(self.fechar(sessao("pc")[:-1] + sessao("pc", 10)[-1:])[0])

    def test_marca_posterior_a_resposta(self):
        dados = sessao("pc")[:-1] + [linha("custom", 28, customType="outro")] + sessao("pc", 20)[-1:]
        self.assertEqual("pc", self.fechar(dados)[0])

    def test_marca_depois_do_fechamento(self):
        self.assertIsNone(self.fechar(sessao("pc")[:-1] + sessao("pc", 9)[-1:])[0])

    def test_troca_dentro_do_mesmo_arquivo(self):
        outra = [e.replace('"r"', '"s"') for e in sessao("mac", 20)[1:]]
        self.assertIsNone(self.fechar(sessao("vps") + outra)[0])

    def test_lacuna_dentro_do_mesmo_arquivo(self):
        outra = sessao("mac", 20)[1].replace('"r"', '"s"')
        self.assertIsNone(self.fechar(sessao("mac") + [outra])[0])

    def test_marca_estranha(self):
        self.assertIsNone(self.fechar(sessao(["vps"]))[0])

    def test_medicao_remota_recebe_a_mesma_janela(self):
        meta = self.worker("a", host="vps", started=utc(60), closed=utc(10))
        with patch.object(self.crew.remote(), "ssh", return_value="null") as ssh:
            self.metricas.medida(meta)
        self.assertEqual(shlex.split(ssh.call_args.args[1])[-2:], [utc(60), utc(10)])

    def test_recolher_nao_retroatribui(self):
        self.sessao(self.worker("a", closed=utc(10)), sessao("mac"))
        self.metricas.recolher()
        [m] = self.gravadas()
        self.assertIsNone(m["maquina"])
