import json
import os
import shutil
import subprocess
import time
import unittest
from pathlib import Path

from scripts.crew_pasta import pasta_temporaria, sem_o_time
from scripts.test_crew import utc_minutes_ago
from scripts.test_crew_vigia import VigiaCase

SCRIPTS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPTS)
EXTENSION = str(Path(ROOT, ".pi/extensions/crew-cota.ts"))
NODE = shutil.which("node")

HARNESS = """import { pathToFileURL } from "node:url";

const handlers = {};
const pi = { on: (name, handler) => { handlers[name] = handler; } };
const statuses = [];
const ctx = { cwd: process.env.PI_CWD, ui: { setStatus: (key, text) => statuses.push([key, text]) } };
const module = await import(pathToFileURL(process.env.EXTENSION).href);
module.default(pi);
for (const headers of JSON.parse(process.env.RESPOSTAS)) {
  await handlers.after_provider_response({ status: 200, headers }, ctx);
}
console.log(JSON.stringify(statuses));
"""

PONTE_SO_SEMANA = {
    "anthropic-ratelimit-unified-status": "allowed",
    "anthropic-ratelimit-unified-reset": "1795989600",
    "anthropic-ratelimit-unified-representative-claim": "seven_day",
    "anthropic-ratelimit-unified-overage-status": "rejected",
    "anthropic-ratelimit-unified-7d-utilization": "0.4",
    "anthropic-ratelimit-unified-7d-reset": "1795989600",
}
PONTE_COM_5H = dict(
    PONTE_SO_SEMANA,
    **{
        "anthropic-ratelimit-unified-status": "allowed_warning",
        "anthropic-ratelimit-unified-representative-claim": "five_hour",
        "anthropic-ratelimit-unified-7d-utilization": "0.41",
        "anthropic-ratelimit-unified-5h-utilization": "0.87",
        "anthropic-ratelimit-unified-5h-reset": "1795972800",
        "anthropic-ratelimit-unified-overage-status": "allowed",
        "anthropic-ratelimit-unified-overage-reset": "1796000000",
    },
)

QUOTA_AXI = {
    "generatedAt": "2026-11-27T09:07:38.628Z",
    "schemaVersion": 5,
    "providers": [
        {
            "provider": "claude",
            "plan": "max",
            "windows": [
                {
                    "id": "seven_day",
                    "label": "week",
                    "kind": "weekly",
                    "resetsAt": "2026-11-29T21:59:59.980947+00:00",
                    "percentRemaining": 23,
                },
                {
                    "id": "model:fable",
                    "label": "Fable week",
                    "kind": "model",
                    "resetsAt": "2026-11-29T21:59:59.981094+00:00",
                    "percentRemaining": 91,
                },
            ],
            "state": {"status": "fresh", "stale": False},
        }
    ],
}
QUOTA_AXI_COM_5H_E_EXTRA = {
    "providers": [
        {
            "provider": "claude",
            "windows": [
                {
                    "id": "five_hour",
                    "kind": "session",
                    "resetsAt": "2026-11-27T12:00:00+00:00",
                    "percentRemaining": 100,
                },
                {"id": "seven_day", "kind": "weekly", "resetsAt": "2026-11-29T22:00:00+00:00", "percentRemaining": 0},
                {"id": "extra_usage", "kind": "credits", "percentRemaining": 75, "spentUsd": 12.5, "limitUsd": 50},
            ],
        }
    ],
}


@unittest.skipUnless(NODE, "node is not installed")
class Rodape(unittest.TestCase):
    def setUp(self):
        self.tmp = pasta_temporaria(self, "crew-teste-")
        self.state = os.path.join(self.tmp, "state")

    def chamadas(self, respostas):
        harness = os.path.join(self.tmp, "harness.mjs")
        with open(harness, "w", encoding="utf-8") as f:
            f.write(HARNESS)
        env = dict(
            sem_o_time(os.environ),
            EXTENSION=EXTENSION,
            PI_CWD=self.tmp,
            CREW_STATE_DIR=self.state,
            RESPOSTAS=json.dumps(respostas),
        )
        feito = subprocess.run([NODE, harness], env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(feito.returncode, 0, feito.stderr)
        return json.loads(feito.stdout.strip().splitlines()[-1])

    def arquivo(self):
        with open(os.path.join(self.state, "_cota.json"), encoding="utf-8") as f:
            return json.load(f)

    def test_a_chamada_so_com_a_semana_grava_o_arquivo_no_formato_da_pesquisa(self):
        self.chamadas([PONTE_SO_SEMANA])
        gravado = self.arquivo()
        self.assertRegex(gravado.pop("at"), r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(gravado.pop("host"), "pc" if os.name == "nt" else "vps")
        self.assertEqual(
            gravado,
            {
                "fonte": "bridge",
                "status": "allowed",
                "limitante": "seven_day",
                "janelas": {"5h": None, "7d": {"usado": 40, "reset": "2026-11-29T22:00:00Z", "status": "allowed"}},
                "extra": {"status": "rejected", "reset": None, "ligado": None, "gasto_usd": None, "limite_usd": None},
            },
        )

    def test_com_as_duas_janelas_o_arquivo_traz_porcentagem_de_0_a_100_e_o_aviso(self):
        self.chamadas([PONTE_COM_5H])
        gravado = self.arquivo()
        self.assertEqual(gravado["status"], "allowed_warning")
        self.assertEqual(gravado["limitante"], "five_hour")
        self.assertEqual(gravado["janelas"]["5h"]["usado"], 87)
        self.assertEqual(gravado["janelas"]["7d"]["usado"], 41)
        self.assertEqual(gravado["extra"]["status"], "allowed")
        self.assertEqual(gravado["extra"]["reset"], "2026-11-30T00:53:20Z")
        self.assertEqual(gravado["janelas"]["5h"]["reset"], "2026-11-29T17:20:00Z")

    def test_o_rodape_do_claude_mostra_so_a_semana_mesmo_quando_o_aviso_e_de_5h(self):
        statuses = self.chamadas([PONTE_COM_5H, PONTE_SO_SEMANA])
        self.assertEqual(statuses, [["cota", "Uso 7d: Claude 41%"], ["cota", "Uso 7d: Claude 40%"]])

    def test_a_semana_zerada_nao_se_confunde_com_sem_leitura(self):
        campo = "anthropic-ratelimit-unified-7d-utilization"
        statuses = self.chamadas([dict(PONTE_COM_5H, **{campo: valor}) for valor in ("0", "", "invalido")])
        self.assertEqual([s[1] for s in statuses], ["Uso 7d: Claude 0%", "Uso 7d: Claude —", "Uso 7d: Claude —"])

    def test_cada_chamada_regrava_o_arquivo_e_vale_a_ultima(self):
        self.chamadas([PONTE_COM_5H, PONTE_SO_SEMANA])
        self.assertEqual(self.arquivo()["janelas"]["7d"]["usado"], 40)
        self.assertIsNone(self.arquivo()["janelas"]["5h"])

    def test_resposta_sem_cabecalho_de_cota_nao_grava_nem_mexe_no_rodape(self):
        statuses = self.chamadas([{"content-type": "text/event-stream"}])
        self.assertFalse(os.path.exists(os.path.join(self.state, "_cota.json")))
        self.assertEqual([s for s in statuses if s[1]], [])

    def test_gravacao_que_falha_nao_derruba_o_pi_e_o_rodape_segue(self):
        os.makedirs(os.path.join(self.state, "_cota.json"))
        statuses = self.chamadas([PONTE_COM_5H])
        self.assertEqual(statuses[-1][1], "Uso 7d: Claude 41%")


PI_COM_COTA = """import { pathToFileURL } from "node:url";
const handlers = {}, lines = [];
const extension = await import(pathToFileURL(process.env.EXTENSION).href);
extension.default({on: (name, callback) => handlers[name] = callback});
let loaded;
const cache = new Promise(resolve => loaded = resolve);
const modelRegistry = {isUsingOAuth: ({provider}) => JSON.parse(process.env.OAUTH).includes(provider)};
if (process.env.WIDTH) Object.defineProperty(process.stdout, "columns", {value: Number(process.env.WIDTH)});
const ctx = { cwd: process.cwd(), mode: "tui", modelRegistry, ui: { setStatus(key, text) {
  lines.push([key, text]);
  if (text?.includes("Gemini")) loaded();
}}};
const start = handlers.session_start({}, ctx);
if (start?.then) throw Error("a abertura esperou pela consulta");
const bridge = () => handlers.after_provider_response({ headers: JSON.parse(process.env.BRIDGE) }, ctx);
if (process.env.BEFORE) bridge();
await cache;
bridge();
handlers.session_shutdown();
console.log(JSON.stringify(lines));
"""


@unittest.skipUnless(NODE, "node is not installed")
class Linha(unittest.TestCase):
    def linhas(self, dados, antes=False, oauth=(), largura=""):
        pasta = Path(pasta_temporaria(self, "pi-cota-"))
        inicio = time.time() - 10
        cache = dict(dados, at=inicio, ate=inicio + 300)
        (pasta / "_cota-inline.json").write_text(json.dumps(cache))
        env = dict(
            HOME=str(pasta),
            USERPROFILE=str(pasta),
            TIME_STATE_DIR=str(pasta),
            PI_CODING_AGENT_DIR=str(pasta),
            WIDTH=largura,
            PATH=os.path.dirname(shutil.which("python" if os.name == "nt" else "python3")),
            EXTENSION=EXTENSION,
            BRIDGE=json.dumps(PONTE_COM_5H),
            BEFORE="1" if antes else "",
            OAUTH=json.dumps(oauth),
        )
        if "SYSTEMROOT" in os.environ:
            env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
        feito = subprocess.run(
            [NODE, "--input-type=module", "-e", PI_COM_COTA],
            cwd=pasta,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=10,
        )
        self.assertEqual(feito.returncode, 0, feito.stderr)
        return json.loads(feito.stdout)

    def test_abre_sem_chamar_modelo_e_atualiza_so_a_semana_do_claude(self):
        dados = dict(claude=[0], codex=[dict(semana=62, horas=80)], gemini=[dict(semana=None, horas=0)])
        self.assertEqual(
            self.linhas(dados),
            [
                ["cota", "Uso 7d/5h: Claude 0% · Codex 62% · Gemini —/0%"],
                ["cota", "Uso 7d/5h: Claude 41% · Codex 62% · Gemini —/0%"],
            ],
        )

    def test_numera_por_provedor_e_cache_nao_desfaz_resposta_mais_nova(self):
        dados = dict(
            claude=[0],
            codex=[dict(semana=0, horas=81), dict(semana=None, horas=70)],
            gemini=[dict(semana=5, horas=20), dict(semana=100, horas=None)],
        )
        esperado = "Uso 7d/5h: Claude 41% · Codex 1 0%/81% · Codex 2 — · Gemini 1 5%/20% · Gemini 2 100%/—"
        self.assertEqual(
            self.linhas(dados, antes=True),
            [
                ["cota", "Uso 7d: Claude 41%"],
                ["cota", esperado],
                ["cota", esperado],
            ],
        )

    def test_o_login_com_chatgpt_no_pi_e_o_segundo_codex_sem_herdar_a_cota_do_primeiro(self):
        dados = dict(claude=[], codex=[dict(semana=16, horas=100)], gemini=[dict(semana=1, horas=2)])
        ambos = ("openai-codex", "openai")
        self.assertEqual(
            self.linhas(dados, oauth=ambos)[0][1], "Uso 7d/5h: Codex 1 16%/100% · Codex 2 — · Gemini 1%/2%"
        )
        dados["codex"] = []
        self.assertEqual(self.linhas(dados, oauth=ambos)[0][1], "Uso 7d/5h: Codex 1 — · Codex 2 — · Gemini 1%/2%")
        self.assertEqual(self.linhas(dados, oauth=("openai",))[0][1], "Uso 7d/5h: Codex — · Gemini 1%/2%")
        self.assertEqual(self.linhas(dados)[0][1], "Uso 7d/5h: Gemini 1%/2%")

    def test_o_rodape_cabe_em_oitenta_colunas_com_as_duas_contas_e_o_alerta(self):
        dados = dict(
            claude=[70],
            codex=[dict(semana=16, horas=100)],
            gemini=[dict(semana=46, horas=83), dict(semana=100, horas=None)],
        )
        linha = self.linhas(dados, oauth=("openai",), largura="80")[0][1]
        self.assertEqual(linha, "Uso 7d/5h Claude 70% Codex 1 16%/100% Codex 2 — Gemini 1 46%/83% Gemini 2 100%/—")
        self.assertLessEqual(len(linha), 80)

    def test_quando_a_forma_compacta_nao_cabe_o_nome_do_provedor_aparece_uma_vez(self):
        cheia = dict(semana=100, horas=100)
        dados = dict(claude=[100], codex=[cheia], gemini=[cheia, cheia])
        linha = self.linhas(dados, oauth=("openai",), largura="80")[0][1]
        self.assertEqual(linha, "Uso 7d/5h Claude 100% Codex 1 100%/100% 2 — Gemini 1 100%/100% 2 100%/100%")
        self.assertLessEqual(len(linha), 80)

    def test_a_forma_compacta_que_ocupa_a_largura_toda_mantem_os_nomes(self):
        dados = dict(claude=[], codex=[], gemini=[dict(semana=1, horas=2), dict(semana=3, horas=4)])
        inteira = "Uso 7d/5h: Gemini 1 1%/2% · Gemini 2 3%/4%"
        self.assertEqual(self.linhas(dados, largura=str(len(inteira)))[0][1], inteira)
        compacta = "Uso 7d/5h Gemini 1 1%/2% Gemini 2 3%/4%"
        self.assertEqual(self.linhas(dados, largura=str(len(compacta)))[0][1], compacta)
        curta = "Uso 7d/5h Gemini 1 1%/2% 2 3%/4%"
        self.assertEqual(self.linhas(dados, largura=str(len(compacta) - 1))[0][1], curta)


class Vigia(VigiaCase):
    def setUp(self):
        super().setUp()
        self.cota = self.crew.module("crew_cota")
        self.leituras = []
        self.quota_axi = QUOTA_AXI
        self.cota.ler = self.ler
        self.add_worker()

    def ler(self):
        self.leituras.append(1)
        if isinstance(self.quota_axi, Exception):
            raise self.quota_axi
        return self.quota_axi

    def grava(self, minutos, **campos):
        os.makedirs(self.state, exist_ok=True)
        corpo = dict(
            at=utc_minutes_ago(minutos),
            fonte="bridge",
            host="pc",
            status="allowed",
            limitante="seven_day",
            janelas={"5h": None, "7d": {"usado": 1, "reset": "2026-11-29T22:00:00Z", "status": "allowed"}},
            extra={},
        )
        with open(os.path.join(self.state, "_cota.json"), "w", encoding="utf-8") as f:
            json.dump(dict(corpo, **campos), f)

    def arquivo(self):
        with open(os.path.join(self.state, "_cota.json"), encoding="utf-8") as f:
            return json.load(f)

    def tentativa(self):
        with open(os.path.join(self.state, "cota-tentativa.json"), encoding="utf-8") as f:
            return json.load(f)

    def test_leitura_de_mais_de_15_min_e_refeita_pelo_quota_axi(self):
        self.grava(16)
        self.rodada()
        self.assertEqual(len(self.leituras), 1)
        self.assertEqual(self.arquivo()["fonte"], "quota-axi")

    def test_leitura_de_menos_de_15_min_fica_como_esta(self):
        self.grava(14)
        self.rodada()
        self.assertEqual(self.leituras, [])
        self.assertEqual(self.arquivo()["fonte"], "bridge")

    def test_sem_arquivo_o_vigia_le_pelo_quota_axi(self):
        self.rodada()
        self.assertEqual(len(self.leituras), 1)

    def test_arquivo_ilegivel_conta_como_velho(self):
        os.makedirs(self.state, exist_ok=True)
        with open(os.path.join(self.state, "_cota.json"), "w", encoding="utf-8") as f:
            f.write("{pela metade")
        self.rodada()
        self.assertEqual(self.arquivo()["fonte"], "quota-axi")

    def test_o_arquivo_bate_com_o_que_o_quota_axi_disse(self):
        self.grava(60)
        self.rodada()
        gravado = self.arquivo()
        self.assertRegex(gravado.pop("at"), r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertIn(gravado.pop("host"), ("pc", "vps", "mac"))
        self.assertEqual(
            gravado,
            {
                "fonte": "quota-axi",
                "status": "allowed",
                "limitante": "seven_day",
                "janelas": {"5h": None, "7d": {"usado": 77, "reset": "2026-11-29T22:00:00Z", "status": "allowed"}},
                "extra": {"status": "rejected", "reset": None, "ligado": False, "gasto_usd": None, "limite_usd": None},
            },
        )

    def test_com_5h_e_extra_usage_o_arquivo_traz_o_gasto_e_o_limite(self):
        self.quota_axi = QUOTA_AXI_COM_5H_E_EXTRA
        self.rodada()
        gravado = self.arquivo()
        self.assertEqual(gravado["janelas"]["5h"]["usado"], 0)
        self.assertEqual(gravado["janelas"]["7d"]["usado"], 100)
        self.assertEqual(gravado["status"], "rejected")
        self.assertEqual(gravado["limitante"], "seven_day")
        self.assertEqual(
            gravado["extra"], {"status": "allowed", "reset": None, "ligado": True, "gasto_usd": 12.5, "limite_usd": 50}
        )

    def test_quota_axi_que_falha_nao_derruba_a_volta_nem_apaga_a_leitura_velha(self):
        self.grava(60)
        self.quota_axi = self.crew.Fail("cota", "sem rede")
        self.add_events([dict(kind="decision_needed", id="D7", question="Qual banco usamos?")])
        avisos = self.rodada()
        self.assertEqual(self.arquivo()["fonte"], "bridge")
        self.assertEqual(len(avisos), 1)
        self.assertEqual(self.tentativa()["erro"], "sem rede")

    def test_depois_de_uma_falha_o_vigia_espera_um_minuto_para_tentar_de_novo(self):
        self.quota_axi = self.crew.Fail("cota", "sem rede")
        self.rodada(minutos=0.3)
        self.rodada(minutos=0.3)
        self.assertEqual(len(self.leituras), 1)
        self.rodada(minutos=1)
        self.assertEqual(len(self.leituras), 2)

    def test_resposta_do_quota_axi_sem_a_conta_claude_conta_como_falha(self):
        self.quota_axi = {"providers": [{"provider": "claude", "notSetUp": True, "windows": []}]}
        self.rodada()
        self.assertFalse(os.path.exists(os.path.join(self.state, "_cota.json")))
        self.assertIn("conta Claude", self.tentativa()["erro"])

    def test_credencial_que_falta_aparece_no_erro_da_tentativa(self):
        self.quota_axi = {
            "providers": [
                {
                    "provider": "claude",
                    "windows": [],
                    "notSetUp": True,
                    "state": {"status": "auth_required", "error": "credentials_missing"},
                }
            ]
        }
        self.rodada()
        self.assertIn("credentials_missing", self.tentativa()["erro"])

    def test_extra_usage_ligado_sem_limite_nao_derruba_a_volta(self):
        semana = {"id": "seven_day", "resetsAt": "2026-11-29T22:00:00+00:00", "percentRemaining": 30}
        extra = {"id": "extra_usage", "kind": "credits", "spentUsd": 3}
        self.quota_axi = {"providers": [{"provider": "claude", "windows": [semana, extra]}]}
        self.rodada()
        self.assertEqual(self.arquivo()["janelas"]["7d"]["usado"], 70)
        self.assertEqual(
            self.arquivo()["extra"],
            {"status": "allowed", "reset": None, "ligado": True, "gasto_usd": 3, "limite_usd": None},
        )

    def test_leitura_num_formato_estranho_vira_falha_sem_derrubar_a_volta(self):
        self.quota_axi = {"providers": [{"provider": "claude", "windows": [{"id": "seven_day"}]}]}
        self.rodada()
        self.assertFalse(os.path.exists(os.path.join(self.state, "_cota.json")))
        self.assertIn("conta Claude", self.tentativa()["erro"])


if __name__ == "__main__":
    unittest.main()
