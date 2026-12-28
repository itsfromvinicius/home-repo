import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from scripts import crew
from scripts.crew_pasta import pasta_temporaria, sem_o_time
from scripts.test_crew_aviso import PANE, ROOT
from scripts.test_crew_aviso_dono import PI
from scripts.test_crew_chefes import ChefesCase

EXTENSAO = str(ROOT / ".pi/extensions/crew-aviso.ts")
FALA = "[mesa] o dono escreveu na página dele (m-1): pare"
OUTRA = "[mesa] o dono escreveu na página dele (m-2): siga"
COBRANCA = "[mesa] novo na página do dono: pedido sem estado"
REPETIDA = crew.module("crew_falas").REPETIDA

PI_DE_MENTIRA = """
const [extensao, caixa, raiz, roteiro] = process.argv.slice(1);
const { passos, envios, entradas, conversa } = JSON.parse(roteiro);
const fs = await import("node:fs");
const handlers = {}, enviadas = [], avisos = [];
let ocupado = false, passar;
globalThis.setInterval = (volta) => { passar = volta; return {}; };
const pi = {
  on: (nome, fn) => { handlers[nome] = fn; },
  sendMessage: (mensagem) => {
    const como = envios.shift();
    if (como === "erro") throw new Error("recusado");
    if (como !== "adiado") ocupado = true;
    enviadas.push(mensagem);
    if (como?.chega) fs.appendFileSync(caixa, como.chega + "\\n");
    if (como?.entra) entradas.push({ type: "custom_message", ...mensagem });
  },
};
const ctx = { cwd: raiz, isIdle: () => !ocupado, ui: { notify: (texto) => avisos.push(texto) },
  sessionManager: { getSessionId: () => "chief", getSessionFile: () => conversa, getEntries: () => entradas } };
const acoes = {
  passa: () => passar(),
  ocupa: () => { ocupado = true; },
  para: () => { ocupado = false; },
  comeca: () => { ocupado = true; return handlers.before_agent_start({}, ctx); },
  entra: () => entradas.push({ type: "custom_message", ...enviadas.at(-1) }),
};
(await import(new URL("file://" + extensao).href)).default(pi);
await handlers.session_start({}, ctx);
for (const passo of passos) await (acoes[passo] ?? (() => fs.appendFileSync(caixa, passo + "\\n")))();
console.log(JSON.stringify({ enviadas, avisos, entradas }));
"""

PI_DE_VERDADE = """
const [base, extensao, caixa, linha, caso] = process.argv.slice(1);
const fs = await import("node:fs");
const pacote = nome => import(new URL("file://" + base + "/" + nome + "/dist/index.js").href);
const { createAgentSession, DefaultResourceLoader, SessionManager, SettingsManager, ModelRuntime } = await pacote("pi-coding-agent");
const { fauxProvider, fauxAssistantMessage } = await pacote("pi-ai");
const agentDir = process.env.CREW_STATE_DIR, cwd = process.cwd(), faux = fauxProvider(), erros = [];
const espera = ms => new Promise(r => setTimeout(r, ms));
faux.setResponses(Array.from({ length: 9 }, () => fauxAssistantMessage("fim")));
const modelRuntime = await ModelRuntime.create({ authPath: agentDir + "/auth.json", modelsPath: null, refreshOnCreate: false });
modelRuntime.registerNativeProvider(faux.provider);
let demorou = false;
const fimLento = pi => pi.on("agent_settled", async () => {
  if (caso !== "fim lento" || demorou) return;
  demorou = true;
  fs.writeFileSync(caixa, linha + "\\n");
  await espera(400);
});
const settingsManager = SettingsManager.inMemory();
const resourceLoader = new DefaultResourceLoader({ cwd, agentDir, settingsManager, noExtensions: true, noSkills: true, noContextFiles: true,
  noPromptTemplates: true, noThemes: true, additionalExtensionPaths: [extensao], extensionFactories: [fimLento] });
await resourceLoader.reload();
const sessionManager = SessionManager.create(cwd, agentDir + "/conversas");
const { session } = await createAgentSession({ cwd, agentDir, modelRuntime, model: faux.getModel(), resourceLoader, settingsManager, sessionManager });
const conversa = () => sessionManager.getSessionFile();
const travar = () => { fs.renameSync(conversa(), conversa() + ".guardada"); fs.mkdirSync(conversa()); };
const soltar = () => { fs.rmdirSync(conversa()); fs.renameSync(conversa() + ".guardada", conversa()); };
await session.bindExtensions({ onError: (erro) => {
  if (erro.event !== "send_message") return;
  erros.push(erro.error);
  if (caso === "uma falha" && erros.length === 1) soltar();
} });
await session.prompt("comece");
await session.waitForIdle();
if (caso.endsWith("falha")) travar();
if (caso !== "fim lento") fs.writeFileSync(caixa, linha + "\\n");
await espera(1500);
await session.waitForIdle();
if (caso === "sempre falha") soltar();
const gravadas = fs.readFileSync(conversa(), "utf8").split("\\n").filter(Boolean).map(l => JSON.parse(l))
  .filter(e => e.type === "custom_message").map(e => e.content);
console.log(JSON.stringify({ gravadas, erros }));
process.exit(0);
"""


class CaixaDoChief(unittest.TestCase):
    def setUp(self):
        self.tmp = pasta_temporaria(self, "crew-falas-")
        self.caixa = Path(self.tmp, "_chief", "chief.inbox")
        self.caixa.parent.mkdir()

    def node(self, codigo, *args, **ambiente):
        env = {k: v for k, v in sem_o_time(os.environ).items() if k != "CREW_STATE_FILE"}
        env.update(HERDR_ENV="1", HERDR_PANE_ID=PANE, CREW_STATE_DIR=self.tmp, CREW_AVISO_MS="30", **ambiente)
        feito = subprocess.run(
            ["node", "--input-type=module", "-e", codigo, *args],
            capture_output=True,
            text=True,
            env=env,
            encoding="utf-8",
            timeout=60,
            cwd=ROOT,
        )
        self.assertEqual(feito.returncode, 0, feito.stderr)
        return json.loads(feito.stdout.strip().splitlines()[-1])

    def guardadas(self, caixa=None):
        arquivo = Path(str(caixa or self.caixa) + ".falas")
        return [json.loads(x) for x in arquivo.read_text(encoding="utf-8").splitlines()] if arquivo.exists() else []


@unittest.skipUnless(shutil.which("node"), "node não está instalado")
class FalaSoSaiDepoisDeEntrar(CaixaDoChief):
    def pi(self, *passos, envios=(), entradas=(), conversa=None):
        roteiro = dict(passos=passos, envios=envios, entradas=entradas, conversa=conversa)
        self.saida = self.node(PI_DE_MENTIRA, EXTENSAO, str(self.caixa), str(ROOT), json.dumps(roteiro))
        return [mensagem["content"] for mensagem in self.saida["enviadas"]]

    def test_fala_que_entrou_vai_uma_vez_e_sai_do_disco(self):
        self.assertEqual(self.pi(FALA, "passa", "entra", "para", "passa", "passa"), [FALA])
        self.assertEqual(self.guardadas(), [])

    def test_envio_engolido_com_o_pi_parado_repete_com_a_marca_ate_entrar(self):
        enviadas = self.pi(FALA, "passa", "para", "passa", "entra", "para", "passa", "passa")
        self.assertEqual(enviadas, [FALA, FALA + REPETIDA])
        self.assertEqual((self.guardadas(), self.saida["avisos"]), ([], []))

    def test_com_o_pi_ocupado_a_fala_espera_no_disco_sem_repetir(self):
        self.assertEqual(self.pi("ocupa", FALA, "passa", "passa", "passa"), [FALA])
        self.assertEqual([f["line"] for f in self.guardadas()], [FALA])

    def test_depois_de_tres_tentativas_fica_guardada_avisa_uma_vez_e_nao_segura_a_proxima(self):
        enviadas = self.pi(FALA, *["passa", "para"] * 6, OUTRA, "passa")
        self.assertEqual(enviadas, [FALA, FALA + REPETIDA, FALA + REPETIDA, OUTRA])
        self.assertEqual(
            [(f["line"], f["vezes"], f["parada"]) for f in self.guardadas()], [(FALA, 3, True), (OUTRA, 1, False)]
        )
        self.assertEqual(len(self.saida["avisos"]), 1)

    def test_erro_na_hora_nao_ganha_marca_e_tambem_para_na_terceira(self):
        self.assertEqual(self.pi(FALA, "ocupa", "passa", "passa", envios=["erro"]), [FALA])
        self.caixa.with_name("chief.inbox.falas").unlink()
        self.assertEqual(self.pi(FALA, *["passa"] * 6, envios=["erro"] * 6), [])
        self.assertEqual([(f["vezes"], f["parada"]) for f in self.guardadas()], [(3, True)])

    def test_erro_na_hora_depois_de_entrega_incerta_mantem_a_marca(self):
        enviadas = self.pi(FALA, "passa", "para", "passa", "passa", envios=["ok", "erro"])
        self.assertEqual(enviadas, [FALA, FALA + REPETIDA])

    def test_erro_no_envio_seguinte_nao_repete_a_fala(self):
        enviadas = self.pi(FALA, COBRANCA, "passa", "entra", "para", "passa", envios=["ok", "erro"])
        self.assertEqual(enviadas, [FALA, COBRANCA])

    def test_fala_que_chega_durante_envio_tambem_espera_confirmacao(self):
        enviadas = self.pi(
            FALA,
            "passa",
            "para",
            "passa",
            "para",
            "passa",
            "entra",
            "para",
            "passa",
            envios=[dict(chega=OUTRA, entra=True)],
        )
        self.assertEqual(enviadas, [FALA, OUTRA, OUTRA + REPETIDA])
        ids = [m["details"]["falas"] for m in self.saida["enviadas"]]
        self.assertNotEqual(ids[0], ids[1])
        self.assertEqual(ids[1], ids[2])
        self.assertEqual(self.guardadas(), [])

    def test_envio_adiado_pelo_fim_da_volta_nao_conta_como_perdido(self):
        adiada = [FALA, "passa", "passa", "passa"]
        self.assertEqual(self.pi(*adiada, envios=["adiado"]), [FALA])
        self.caixa.with_name("chief.inbox.falas").unlink()
        self.assertEqual(self.pi(*adiada, "comeca", "para", "passa", envios=["adiado"]), [FALA, FALA + REPETIDA])

    def test_queda_depois_do_envio_repete_so_se_a_fala_nao_entrou(self):
        self.pi(FALA, "passa")
        guardada = Path(str(self.caixa) + ".falas").read_text(encoding="utf-8")
        self.assertEqual(self.pi("passa"), [FALA + REPETIDA])
        Path(str(self.caixa) + ".falas").write_text(guardada, encoding="utf-8")
        entrou = dict(type="custom_message", customType="time", details=dict(falas=[json.loads(guardada)["id"]]))
        self.assertEqual(self.pi("passa", entradas=[entrou]), [])
        self.assertEqual(self.guardadas(), [])

    def test_queda_ao_guardar_nao_duplica_a_fala(self):
        for vezes in (0, 3):
            with self.subTest(vezes=vezes):
                fala = dict(id="f-1", at="x", line=FALA, vezes=vezes, incerta=False, parada=vezes == 3)
                Path(str(self.caixa) + ".falas").write_text(json.dumps(fala) + "\n", encoding="utf-8")
                Path(str(self.caixa) + ".taken").write_text(FALA + "\ncomum\n", encoding="utf-8")
                self.assertEqual(self.pi("ocupa", "passa", "passa"), [FALA])
                self.assertEqual(self.caixa.read_text(encoding="utf-8"), "comum\n")
                self.caixa.unlink()

    def test_conversa_que_ainda_nao_esta_no_disco_nao_confirma(self):
        conversa = Path(self.tmp, "conversa.jsonl")
        passos = [FALA, "passa", "entra", "passa"]
        self.pi(*passos, conversa=str(conversa))
        self.assertEqual(len(self.guardadas()), 1)
        entradas = self.saida["entradas"]
        conversa.touch()
        self.assertEqual(self.pi("passa", conversa=str(conversa), entradas=entradas), [])
        self.assertEqual(self.guardadas(), [])


@unittest.skipUnless(shutil.which("node") and (PI / "pi-coding-agent").exists(), "o Pi não está instalado")
class FalaNoPiDeVerdade(CaixaDoChief):
    def caso(self, nome):
        self.caixa = self.caixa.with_name("w3_p3.inbox")
        return self.node(PI_DE_VERDADE, str(PI), EXTENSAO, str(self.caixa), FALA, nome)

    def test_sem_falha_a_fala_entra_uma_vez(self):
        self.assertEqual(self.caso("normal"), dict(gravadas=[FALA], erros=[]))
        self.assertEqual(self.guardadas(), [])

    def test_no_fim_lento_de_uma_volta_a_fala_entra_uma_vez(self):
        self.assertEqual(self.caso("fim lento"), dict(gravadas=[FALA], erros=[]))
        self.assertEqual(self.guardadas(), [])

    def test_falha_ao_gravar_com_o_chief_parado_nao_perde_a_fala(self):
        saida = self.caso("uma falha")
        self.assertEqual((saida["gravadas"], len(saida["erros"])), ([FALA + REPETIDA], 1))
        self.assertEqual(self.guardadas(), [])

    def test_falha_que_nao_passa_guarda_a_fala_depois_de_tres_envios(self):
        saida = self.caso("sempre falha")
        self.assertEqual((saida["gravadas"], len(saida["erros"])), ([], 3))
        self.assertEqual([(f["line"], f["parada"]) for f in self.guardadas()], [(FALA, True)])


class FalaGuardadaNoTime(ChefesCase):
    def setUp(self):
        super().setUp()
        self.falas = self.crew.module("crew_falas")

    def guardar(self, chefe="chief", **campos):
        fala = dict(
            dict(id="f-1", at="x", line=FALA + " || Para ele ler", vezes=3, incerta=True, parada=True), **campos
        )
        self.grava(chefe + ".inbox.falas", json.dumps(fala) + "\n")

    def test_o_vigia_pede_ao_dono_uma_vez_so_pela_fala_que_parou(self):
        self.guardar(parada=False)
        self.assertEqual((self.falas.rodada(), self.crew.decisions()), ("", {}))
        self.guardar()
        self.rodada()
        self.rodada()
        (decisao,) = self.crew.decisions().values()
        self.assertEqual((decisao["para"], decisao["status"], decisao["origem"]), ("dono", "open", "f-1"))
        self.assertIn("conversa de chief depois de 3 tentativas", decisao["question"])
        self.assertIn("«%s»" % FALA, decisao["question"])

    def test_falha_ao_avisar_aparece_e_a_proxima_volta_tenta_de_novo(self):
        self.guardar()
        conversa = self.crew.module("crew_conversa")
        with mock.patch.object(conversa, "register", side_effect=self.crew.Fail("ask", "trancada")):
            self.assertEqual(self.falas.rodada(), "chief: trancada")
        self.falas.rodada()
        self.assertEqual(len(self.crew.decisions()), 1)

    def test_decisao_respondida_nao_e_pedida_de_novo(self):
        self.guardar()
        self.falas.rodada()
        (ident,) = self.crew.decisions()
        self.crew.log_decision(dict(id=ident, status="answered"))
        self.falas.rodada()
        self.assertEqual([(d["id"], d["status"]) for d in self.crew.decisions().values()], [(ident, "answered")])
        self.assertEqual([e["kind"] for e in self.events()].count("decision_needed"), 1)

    def test_frente_com_fala_a_entregar_nao_dorme_e_com_fala_parada_pode(self):
        sono = self.crew.module("crew_chefes_sono")
        self.assertFalse(sono.tem_recado("chief-pm"))
        self.guardar("chief-pm", parada=False)
        self.assertTrue(sono.tem_recado("chief-pm"))
        self.guardar("chief-pm")
        self.assertFalse(sono.tem_recado("chief-pm"))

    def test_frente_que_cai_devolve_a_fala_com_a_marca_so_se_a_entrega_e_incerta(self):
        pedido = "[superior] R1, pedido do dono"
        for campos, marca in (
            (dict(incerta=True, parada=False), REPETIDA),
            (dict(incerta=False, parada=False), ""),
            (dict(incerta=False), REPETIDA),
        ):
            with self.subTest(campos):
                self.grava("chief.inbox", "")
                self.guardar("chief-pm", line=pedido, **campos)
                self.grava("chief-pm.inbox.taken", "[time] a extensão está entregando\n")
                self.assertEqual(self.chefes.recolher("chief-pm", True), 0)
                os.remove(self.chefes.arquivo("chief-pm.inbox.taken"))
                self.assertEqual(self.chefes.recolher("chief-pm", False), 1)
                esperada = "[mesa] volta para você, da caixa de chief-pm: R1, pedido do dono" + marca
                self.assertEqual(self.caixa("chief"), esperada)
                self.assertEqual(self.falas.guardadas("chief-pm"), [])

    def test_linha_estragada_volta_como_esta(self):
        self.assertEqual(self.falas.linha('{"id": "f'), '{"id": "f')


if __name__ == "__main__":
    unittest.main()
