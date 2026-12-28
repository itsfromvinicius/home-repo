import json
import os
import subprocess
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from scripts import agy_contas, crew_cota_inline as cota
from scripts.crew_pasta import pasta_temporaria
from scripts.test_crew import utc_minutes_ago


def login(provedor, *fontes):
    return dict(provider=provedor, sources=[dict(source=nome, status="available") for nome in fontes])


def conta(provedor, chaves, *janelas):
    return dict(provider=provedor, accountKeys=chaves, windows=janelas, state=dict(status="fresh", stale=False))


def agy(*janelas):
    grupos = [dict(buckets=[dict(id="claude-gpt-weekly", remaining_fraction=1)]), dict(buckets=janelas)]
    return dict(status="SUCCESS", command=dict(data=dict(groups=grupos)), response="privado")


class Cotas(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(pasta_temporaria(self, "cota-inline-"))
        self.cache = self.pasta / "_cota-inline.json"
        self.casas = tuple(str(self.pasta / nome) for nome in ("primeira", "segunda"))
        self.logins = []
        self.contas = []
        self.gemini = {}
        self.somente_pi = []
        self.pedidos = []
        self.agora = time.time()
        for troca in (
            patch.object(agy_contas, "CONTAS", self.casas),
            patch.object(cota.shutil, "which", return_value="quota-axi"),
            patch.object(cota.subprocess, "run", self.rodar),
            patch.object(cota.time, "time", lambda: self.agora),
        ):
            troca.start()
            self.addCleanup(troca.stop)

    def conectar(self, indice, resposta):
        casa = self.casas[indice]
        marca = Path(casa, cota.LOGIN_AGY)
        marca.parent.mkdir(parents=True, exist_ok=True)
        marca.touch()
        self.gemini[casa] = resposta

    def rodar(self, comando, env, **opcoes):
        self.pedidos.append(comando)
        self.assertIn("--json", comando)
        self.assertLess(opcoes["timeout"], 30)
        self.assertEqual(opcoes["stderr"], subprocess.DEVNULL)
        if comando[0] != "quota-axi":
            casa = env["HOME"]
            self.assertEqual(comando, [str(Path(casa, "bin", "agy")), "usage", "--json"])
            self.assertEqual(env.get("SSH_CONNECTION"), "1" if casa == self.casas[1] else None)
            resposta = self.gemini[casa]
        elif comando[1] == "auth":
            resposta = dict(auth=self.logins)
        else:
            self.assertIn("--no-credential-refresh", comando)
            self.assertNotIn("--full", comando)
            if env is not None:
                self.assertEqual(list(Path(env["CODEX_HOME"]).iterdir()), [])
                resposta = dict(providers=self.somente_pi)
            else:
                resposta = dict(providers=self.contas)
        if isinstance(resposta, Exception):
            raise resposta
        return subprocess.CompletedProcess(comando, 0, stdout=json.dumps(resposta).encode())

    def test_janelas_contas_distintas_em_ordem_estavel_e_so_numeros_no_cache(self):
        self.logins = [login("codex", "pi:openai-codex-z", "auth-json", "pi:openai", "pi:openai-codex")]
        cinco = dict(id="five_hour", percentUsed=94)
        self.contas = [
            conta("codex", ["openai-codex-z"], cinco, dict(id="weekly", percentRemaining=0)),
            conta("claude", ["default"], cinco, dict(id="seven_day", percentRemaining=63)),
            conta("codex", ["codex-home", "openai-codex"], cinco, dict(id="weekly", percentUsed=0)),
            conta("openai", ["openai"], dict(id="weekly", percentUsed=88)),
        ]
        self.conectar(
            1,
            agy(
                dict(id="gemini-5h", remaining_fraction=0.92, disabled=True),
                dict(id="gemini-weekly", remaining_fraction=0),
            ),
        )
        self.conectar(
            0, agy(dict(id="gemini-weekly", remaining_fraction=1), dict(id="gemini-5h", remaining_fraction=0.2479))
        )
        esperado = dict(
            at=self.agora,
            ate=self.agora + 300,
            claude=[37],
            codex=[dict(semana=0, horas=94), dict(semana=100, horas=94)],
            gemini=[dict(semana=0, horas=75), dict(semana=100, horas=None)],
        )
        self.assertEqual(cota.leitura(self.pasta), esperado)
        self.assertEqual(json.loads(self.cache.read_text()), esperado)
        self.assertFalse((self.pasta / "_cota.json").exists())

    def test_cli_e_pi_com_logins_diferentes_quando_o_quota_axi_so_deu_o_nativo(self):
        self.logins = [login("codex", "pi:openai-codex", "auth-json")]
        self.contas = [conta("codex", ["codex-home"], dict(id="weekly", percentUsed=7))]
        self.somente_pi = [conta("codex", ["openai-codex"], dict(id="weekly", percentUsed=9))]
        self.assertEqual(cota.leitura(self.pasta)["codex"], [dict(semana=9, horas=None), dict(semana=7, horas=None)])

    def test_falha_ao_medir_nao_duplica_o_login_entre_cli_e_pi(self):
        self.logins = [login("codex", "pi:openai-codex", "auth-json")]
        self.assertEqual(cota.leitura(self.pasta)["codex"], [dict(semana=None, horas=None)])

    def test_openai_api_e_executavel_instalado_sem_login_nao_criam_conta(self):
        self.logins = [login("openai", "pi:openai"), login("codex", "cli-rpc", "pi:openai")]
        self.logins[1]["sources"].append(dict(source="auth-json", status="invalid"))
        self.contas = [
            dict(provider="claude", notSetUp=True),
            dict(provider="codex", accountKeys=["codex-home"], state=dict(status="auth_required")),
        ]
        leitura = cota.leitura(self.pasta)
        for provedor in ("claude", "codex", "gemini"):
            self.assertEqual(leitura[provedor], [])

    def test_falha_de_uma_conta_janela_ausente_e_valores_invalidos_nao_viram_zero(self):
        self.logins = [login("codex", "pi:openai-codex", "pi:openai-codex-b", "pi:openai-codex-c")]
        self.contas = [
            conta("claude", ["default"], dict(id="five_hour", percentUsed=10)),
            conta("codex", ["openai-codex"], dict(id="model:outro:7d", percentRemaining=22)),
            conta("codex", ["openai-codex-b"], dict(id="weekly", percentUsed=40)),
            conta("codex", ["openai-codex-c"], dict(id="weekly", percentUsed=False, percentRemaining=-1)),
        ]
        self.contas[2]["state"]["stale"] = True
        self.conectar(0, subprocess.TimeoutExpired("agy", 12))
        self.conectar(
            1, agy(dict(id="gemini-5h", remaining_fraction=None), dict(id="gemini-weekly", remaining_fraction=0.6))
        )
        leitura = cota.leitura(self.pasta)
        self.assertEqual(leitura["claude"], [None])
        self.assertEqual(leitura["codex"], [dict(semana=None, horas=None)] * 3)
        self.assertEqual(leitura["gemini"], [dict(semana=None, horas=None), dict(semana=40, horas=None)])

    def test_agy_sem_grupos_nao_apaga_o_claude_da_ponte_e_ponte_velha_nao_vale(self):
        self.conectar(1, dict(status="SUCCESS"))
        self.logins = [login("claude", "oauth-file")]
        for idade, esperado in ((1, 0), (16, None)):
            ponte = dict(at=utc_minutes_ago(idade), janelas={"7d": dict(usado=0)})
            (self.pasta / "_cota.json").write_text(json.dumps(ponte))
            leitura = cota.leitura(self.pasta)
            self.assertEqual(leitura["claude"], [esperado])
            self.assertEqual(leitura["gemini"], [dict(semana=None, horas=None)])
            self.agora += 300

    def test_dois_paineis_dividem_uma_leitura_ate_o_limite_da_validade(self):
        self.conectar(0, agy(dict(id="gemini-5h", remaining_fraction=1)))
        with ThreadPoolExecutor(2) as pool:
            a, b = pool.map(cota.leitura, [self.pasta] * 2)
        self.assertEqual(a, b)
        self.assertEqual(len(self.pedidos), 3)
        self.agora += 299
        self.assertEqual(cota.leitura(self.pasta), a)
        self.assertEqual(len(self.pedidos), 3)
        self.agora += 1
        self.conectar(0, OSError())
        self.assertIsNone(cota.leitura(self.pasta)["gemini"][0]["horas"])
        self.assertEqual(len(self.pedidos), 6)

    def test_em_worktrees_diferentes_a_pasta_vem_da_ficha_do_worker(self):
        with patch.dict(os.environ, {"CREW_STATE_FILE": str(self.pasta / "worker" / "state.json")}, clear=True):
            self.assertEqual(cota.pasta_comum(), self.pasta)
