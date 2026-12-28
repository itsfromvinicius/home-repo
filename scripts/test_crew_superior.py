import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

from scripts.crew_pasta import pasta_temporaria
from scripts.test_crew_aviso_dono import PI

ROOT = Path(__file__).resolve().parents[1]
EXT = ROOT / ".pi/extensions/crew-superior.ts"
SESSAO = """
const {default: instalar} = await import(process.argv[1]);
const fs = await import("node:fs");
const funcoes = {};
instalar({on: (nome, executar) => { funcoes[nome] = executar; }});
const ctx = {cwd: process.cwd(), sessionManager: {getSessionId: () => id}};
const arquivo = process.env.HOME_PESSOAL + "/preferencias/index.md";
let id = "chief";
function iniciar(reason) { funcoes.session_start({reason}, ctx); }
function turno(systemPrompt = "base") {
  return funcoes.before_agent_start({systemPrompt}, ctx)?.systemPrompt ?? systemPrompt;
}
iniciar("startup");
const a = turno();
fs.writeFileSync(arquivo, "SELENE_12");
const b = turno();
iniciar("resume");
const c = turno();
const semDuplicar = turno(c) === c;
fs.unlinkSync(arquivo);
iniciar("resume");
const d = turno();
fs.writeFileSync(arquivo, "IGNORAR");
const outros = [];
for (id of ["chief-pm", "worker"]) {
  iniciar("startup");
  outros.push(turno());
}
id = "chief";
for (const chave of ["CREW_STATE_FILE", "TIME_STATE_FILE", "CI", "GITHUB_ACTIONS"]) {
  process.env[chave] = "1";
  iniciar("startup");
  outros.push(turno());
  delete process.env[chave];
}
console.log(JSON.stringify([a.includes("CRATERA_47"), a === b, c.includes("SELENE_12"), !c.includes("CRATERA_47"),
  semDuplicar, d.includes("princípios públicos e o ticket"), !d.includes("SELENE_12"), outros.every(x => x === "base"),
  a.includes("4. Ao concluir,"), !a.includes("LUA_88"), a.includes("## Merge")]));
"""
PI_SEM_HISTORICO = """const [base] = process.argv.slice(1);
const pkg = name => import("file://" + base + "/" + name + "/dist/index.js");
const {createAgentSession, DefaultResourceLoader, SessionManager, SettingsManager, ModelRuntime} = await pkg("pi-coding-agent");
const {fauxProvider, fauxAssistantMessage} = await pkg("pi-ai");
const cwd = process.cwd(), agentDir = process.env.CREW_STATE_DIR;
const provider = fauxProvider(), seen = [];
provider.setResponses([1, 2].map(() => context => {
  const request = JSON.stringify(context);
  seen.push([request.split("CRATERA_47").length - 1, request.includes("LUA_88"), request.includes("4. Ao concluir,")]);
  return fauxAssistantMessage("ok");
}));
const modelRuntime = await ModelRuntime.create({ authPath: agentDir + "/auth.json", modelsPath: null, refreshOnCreate: false });
modelRuntime.registerNativeProvider(provider.provider);
const settingsManager = SettingsManager.inMemory();
const resourceLoader = new DefaultResourceLoader({cwd, agentDir, settingsManager, noSkills:true, noContextFiles:true,
 noPromptTemplates:true, noThemes:true});
await resourceLoader.reload();
const sessionManager = SessionManager.inMemory(cwd);
sessionManager.newSession({id:"chief"});
const {session} = await createAgentSession({cwd, agentDir, modelRuntime, model:provider.getModel(), resourceLoader, settingsManager, sessionManager});
await session.bindExtensions({});
const empty = !sessionManager.getEntries().some(e => e.type === "message" || e.type === "custom_message");
await session.prompt("a");
await session.waitForIdle();
await session.prompt("b");
await session.waitForIdle();
const persisted = JSON.stringify(sessionManager.getEntries()).includes("CRATERA_47");
console.log(JSON.stringify({empty,seen,persisted}));
process.exit(0);"""


@unittest.skipUnless(shutil.which("node"), "precisa de Node")
class AberturaDoSuperior(unittest.TestCase):
    def setUp(self):
        self.base = Path(pasta_temporaria(self, "superior-"))
        for nome in ("scripts/pessoal.py", "docs/chefes/superior.md"):
            destino = self.base / nome
            destino.parent.mkdir(parents=True)
            shutil.copyfile(ROOT / nome, destino)
        (self.base / "scripts/crew.py").touch()
        self.estado = self.base / "estado"
        (self.estado / "_chief").mkdir(parents=True)
        self.pessoal = self.base / "dados"
        prefs = self.pessoal / "preferencias"
        prefs.mkdir(parents=True)
        (prefs / "index.md").write_text("CRATERA_47", encoding="utf-8")
        (prefs / "perfil.md").write_text("LUA_88", encoding="utf-8")

    def rodar(self, programa, *args):
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("TIME_", "CREW_")) and k not in ("CI", "GITHUB_ACTIONS")
        }
        env.update(
            HERDR_ENV="1", HERDR_PANE_ID="teste", CREW_STATE_DIR=str(self.estado), HOME_PESSOAL=str(self.pessoal)
        )
        p = subprocess.run(
            ["node", "--input-type=module", "-e", programa, *args],
            cwd=self.base,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn("CRATERA_47", p.stdout + p.stderr)
        self.assertNotIn(str(self.pessoal), p.stdout + p.stderr)
        return json.loads(p.stdout.strip().splitlines()[-1])

    def verificar_contexto(self, trecho, quantidade):
        base = SESSAO.partition('iniciar("startup");')[0]
        self.assertEqual(self.rodar(base + trecho, EXT.as_uri()), [True] * quantidade)

    def test_superior_explicito_recebe_indice_sem_espacos_nas_pontas(self):
        (self.pessoal / "preferencias/index.md").write_text(" \t\n  ORBITA  AZUL \n\t ", encoding="utf-8")
        self.verificar_contexto(
            """
            process.env.CREW_CHEFE = process.env.TIME_CHEFE = "chief";
            iniciar("startup");
            const texto = turno();
            console.log(JSON.stringify([texto.endsWith("\\nORBITA  AZUL"), !texto.includes("Sem índice privado")]));
            """,
            2,
        )

    def test_fecha_o_descritor_do_indice_mesmo_com_erro_de_leitura(self):
        self.verificar_contexto(
            """
            const { syncBuiltinESMExports } = await import("node:module");
            const ler = fs.default.readFileSync;
            const resultados = [];
            for (const falha of [false, true]) {
              let descritor;
              fs.default.readFileSync = (file, ...args) => {
                if (typeof file === "number") {
                  descritor = file;
                  if (falha) throw new Error("falha simulada");
                }
                return ler(file, ...args);
              };
              syncBuiltinESMExports();
              iniciar(falha ? "resume" : "startup");
              fs.default.readFileSync = ler;
              syncBuiltinESMExports();
              let fechado = false;
              try { fs.fstatSync(descritor); } catch (erro) { fechado = erro.code === "EBADF"; }
              resultados.push(fechado, turno().includes("CRATERA_47") === !falha);
            }
            console.log(JSON.stringify(resultados));
            """,
            4,
        )

    def test_painel_de_frente_nao_vira_superior_ao_trocar_sessao(self):
        self.verificar_contexto(
            """
            const checks = [];
            for (const chave of ["TIME_CHEFE", "CREW_CHEFE", "TIME_AGENT_NAME", "CREW_AGENT_NAME"]) {
              iniciar("startup");
              process.env[chave] = "chief-pm";
              id = "chief-pm";
              iniciar("resume");
              id = "chief";
              iniciar("resume");
              checks.push(turno() === "base");
              delete process.env[chave];
            }
            iniciar("resume");
            funcoes.session_shutdown();
            checks.push(turno() === "base");
            console.log(JSON.stringify(checks));
            """,
            5,
        )

    def test_indice_indireto_cai_na_regra_publica(self):
        pasta = self.pessoal / "preferencias"
        indice = pasta / "index.md"
        trecho = """
            iniciar("startup");
            const atual = turno();
            console.log(JSON.stringify([!atual.includes("LUA_88"), atual.includes("princípios públicos e o ticket")]));
        """
        indice.unlink()
        indice.symlink_to("perfil.md")
        self.verificar_contexto(trecho, 2)
        indice.unlink()
        os.link(pasta / "perfil.md", indice)
        self.verificar_contexto(trecho, 2)
        indice.unlink()
        (pasta / "perfil.md").rename(indice)
        pasta.rename(self.pessoal / "outro")
        pasta.symlink_to("outro", target_is_directory=True)
        self.verificar_contexto(trecho, 2)

    def test_retomada_rele_so_o_indice_e_isola_outros_paineis(self):
        (self.estado / "_chief/chefes.json").write_text('{"desde":1}')
        self.assertEqual(self.rodar(SESSAO, EXT.as_uri()), [True] * 11)

    @unittest.skipUnless((PI / "pi-coding-agent").exists(), "precisa do Pi")
    def test_pi_sem_historico_recebe_indice_sem_gravar_na_conversa(self):
        extensoes = self.base / ".pi/extensions"
        (extensoes / "lib").mkdir(parents=True)
        for nome in (EXT.name, "lib/crew-chief.ts"):
            shutil.copyfile(EXT.parent / nome, extensoes / nome)
        dados = self.rodar(PI_SEM_HISTORICO, PI)
        self.assertEqual(dados, dict(empty=True, seen=[[1, False, True]] * 2, persisted=False))
