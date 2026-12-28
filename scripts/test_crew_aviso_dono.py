import json
import os
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from scripts import crew
from scripts.crew_pasta import pasta_temporaria, sem_o_time
from scripts.test_crew_aviso import PANE, ROOT, EntregaNoNode

PI = Path(os.environ.get("PI_PACOTES", Path.home() / ".local/share/crew/pi/node_modules/@earendil-works"))
PI_REAL_COM_MODELO_DE_MENTIRA = """
const [base, extensao, caixa, linha] = process.argv.slice(1);
const fs = await import("node:fs");
const pacote = nome => import(new URL("file://" + base + "/" + nome + "/dist/index.js").href);
const { createAgentSession, DefaultResourceLoader, SessionManager, SettingsManager, ModelRuntime } = await pacote("pi-coding-agent");
const { fauxProvider, fauxAssistantMessage, fauxToolCall } = await pacote("pi-ai");
const agentDir = process.env.CREW_STATE_DIR, cwd = process.cwd(), faux = fauxProvider(), pedidos = [];
const passo = fala => contexto => { pedidos.push(contexto.messages.map(m => [m.role, JSON.stringify(m.content)])); return fala; };
const usa = () => fauxAssistantMessage(fauxToolCall("demora", {}), { stopReason: "toolUse" });
faux.setResponses([usa(), usa(), fauxAssistantMessage("fim"), fauxAssistantMessage("fim")].map(passo));
const modelRuntime = await ModelRuntime.create({ authPath: agentDir + "/auth.json", modelsPath: null, refreshOnCreate: false });
modelRuntime.registerNativeProvider(faux.provider);
let terminou = 0;
const demora = pi => pi.registerTool({ name: "demora", label: "demora", description: "demora", parameters: { type: "object", properties: {} },
  execute: async () => {
    if (!terminou) fs.writeFileSync(caixa, linha + "\\n");
    for (let i = 0; i < 200 && !terminou && fs.existsSync(caixa); i++) await new Promise(r => setTimeout(r, 50));
    await new Promise(r => setTimeout(r, 100));
    terminou++;
    return { content: [{ type: "text", text: "terminou" }], details: {} };
  } });
const settingsManager = SettingsManager.inMemory();
const resourceLoader = new DefaultResourceLoader({ cwd, agentDir, settingsManager, noExtensions: true, noSkills: true, noContextFiles: true,
  noPromptTemplates: true, noThemes: true, additionalExtensionPaths: [extensao], extensionFactories: [demora] });
await resourceLoader.reload();
const { session } = await createAgentSession({ cwd, agentDir, modelRuntime, model: faux.getModel(), resourceLoader, settingsManager,
  sessionManager: SessionManager.inMemory(cwd) });
await session.bindExtensions({});
await session.prompt("comece");
await session.waitForIdle();
console.log(JSON.stringify({ pedidos, terminou }));
process.exit(0);
"""


class FalaDoDono(EntregaNoNode):
    def test_parado_entrega_a_fala_do_dono_e_a_cobranca(self):
        fala, cobranca = "[mesa] o dono escreveu na Mesa: oi", "[mesa] novo na página do dono: x"
        sent = self.entregar("crew-aviso.ts", [cobranca, fala])["sent"]
        self.assertEqual(
            [(m["content"], *o.values()) for m, o in sent], [(fala, "steer", True), (cobranca, "followUp", True)]
        )

    def test_so_a_fala_do_dono_entra_no_meio_do_turno(self):
        falas = [
            "[mesa] o dono escreveu na página dele (m-1): oi",
            "[mesa] (r-1) o dono respondeu «A?»: Sim",
            "[mesa] (b-1) o dono ENCERROU na página «X»",
            "[mesa] resposta do dono nunca entregue, da página x: oi",
        ]
        for fala in falas:
            self.assertEqual(self.ocupado(["comum", fala]), [(fala, "steer"), ("comum", "followUp")])
        for cobranca in (
            "[mesa] novo na página do dono: pedido sem estado",
            "[mesa] na lista do dono sem jeito de sair sozinho: x",
        ):
            self.assertEqual(self.ocupado(["comum", cobranca]), [(cobranca, "followUp"), ("comum", "followUp")])

    def linha_da_decisao(self, entregar):
        decisoes, ditas = crew.module("crew_decisoes"), []
        d = dict(id="D12", worker="w", desfeita="Sim")
        with (
            mock.patch.multiple(
                decisoes,
                achar=lambda _: d,
                titulo_de=lambda _: "Título (com parênteses)",
                ao_agente=lambda *_, **__: "",
                gravar_se=mock.Mock(),
                ao_chief=lambda texto, d: ditas.append(" ".join(texto.split())),
            ),
            mock.patch.object(crew.module("crew_notas"), "marcar", side_effect=lambda notas, **_: notas),
        ):
            entregar(d)
        return ditas[0]

    def test_decisao_desfeita_e_nota_em_decisao_entram_no_meio_do_turno(self):
        nota = dict(
            evento="e1",
            texto="troque a cor",
            elemento="título",
            opcao="",
            trecho="",
            mexida_at="2026-12-26T10:00:00-03:00",
        )
        desfeita = self.linha_da_decisao(crew.module("crew_decisoes").entregar_desfeita)
        anotada = self.linha_da_decisao(lambda d: crew.module("crew_notas").entregar(d["id"], [nota]))
        for fala, parte in ((desfeita, "Pare o que começou"), (anotada, "troque a cor")):
            self.assertIn(parte, fala)
            self.assertEqual(self.ocupado(["comum", fala]), [(fala, "steer"), ("comum", "followUp")])

    def test_erro_que_o_dono_relatou_vem_antes_das_outras_falas(self):
        comum = "[mesa] (b-1) o dono anotou na página «X»: ficou bom"
        citada = "[mesa] o dono escreveu na página dele (m-1): copiei (m-9), com ERRO"
        erros = [
            "[mesa] (b-2) o dono relatou ERRO e ENCERROU na página «Y»",
            "[mesa] o dono escreveu na página dele (m-2), com ERRO: não abriu",
        ]
        self.assertEqual(
            self.ocupado([comum, citada, "comum", *erros]),
            [("\n".join([*erros, comum, citada]), "steer"), ("comum", "followUp")],
        )

    def test_urgente_automatico_junto_da_fala_continua_no_fim_do_turno(self):
        fala = "[mesa] o dono escreveu na página dele (m-1): oi"
        self.assertEqual(
            self.ocupado([self.auto(kind="gone", texto="fechou"), fala]),
            [(fala, "steer"), ("[time] aviso automático: fechou", "followUp")],
        )

    def test_fala_que_falhou_no_envio_nao_some_nem_repete(self):
        fala = "[mesa] o dono escreveu na página dele (m-1): oi"
        self.assertEqual(self.ocupado(["comum", fala], cenario="retry"), [(fala, "steer"), ("comum", "followUp")])

    @unittest.skipUnless((PI / "pi-coding-agent").exists(), "o Pi não está instalado")
    def test_fala_no_meio_de_uma_ferramenta_no_pi_de_verdade(self):
        def pedido_que_viu(linha):
            pasta = pasta_temporaria(self, "crew-aviso-pi-")
            caixa = Path(pasta, "_chief", "w3_p3.inbox")
            caixa.parent.mkdir()
            env = {k: v for k, v in sem_o_time(os.environ).items() if k != "CREW_STATE_FILE"}
            env.update(HERDR_ENV="1", HERDR_PANE_ID=PANE, CREW_STATE_DIR=pasta, CREW_AVISO_MS="30")
            args = [str(PI), str(ROOT / ".pi/extensions/crew-aviso.ts"), str(caixa), linha]
            feito = subprocess.run(
                ["node", "--input-type=module", "-e", PI_REAL_COM_MODELO_DE_MENTIRA, *args],
                capture_output=True,
                text=True,
                env=env,
                encoding="utf-8",
                timeout=90,
                cwd=ROOT,
            )
            self.assertEqual(feito.returncode, 0, feito.stderr)
            dados = json.loads(feito.stdout.strip().splitlines()[-1])
            self.assertEqual(dados["terminou"], 2)
            onde = [i for i, p in enumerate(dados["pedidos"]) if linha in p[-1][1]]
            return onde, [papel for papel, _ in dados["pedidos"][onde[0]]]

        self.assertEqual(
            pedido_que_viu("[mesa] o dono escreveu na página dele (m-1): pare"),
            ([1], ["system", "user", "assistant", "toolResult", "user"]),
        )
        self.assertEqual(pedido_que_viu("[mesa] novo na página do dono: pedido sem estado")[0], [3])


if __name__ == "__main__":
    unittest.main()
