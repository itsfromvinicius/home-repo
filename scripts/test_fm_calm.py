import os
import subprocess
import tempfile
import unittest
from pathlib import Path

EXTENSAO = Path(__file__).resolve().parents[1] / ".pi/extensions/fm-calm.ts"
PI = r"""
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
const nativas = ['Read','Bash','Edit','Write','Grep','Find','Ls'];
const api = `
export const getKeybindings = () => ({matches: () => true}), getMarkdownTheme = () => ({});
export class UserMessageComponent {}
export class AssistantMessageComponent { updateContent(m) { this.drawn = m.content; } }
export class Container {
  children = [];
  clear() { this.children = []; }
  addChild(c) { this.children.push(c); }
  render() { return this.children.flatMap(c => c.render()); }
}
export class Box extends Container { constructor(pad) { super(); this.pad = pad; } setBgFn() {} }
${nativas.map(t => `export const create${t}ToolDefinition = () => ({name:'${t.toLowerCase()}', ...globalThis.stock});`).join('\n')}`;
registerHooks({resolve: (name, ctx, next) => name.startsWith('@earendil-works/pi-')
  ? {url:'data:text/javascript,' + encodeURIComponent(api), shortCircuit:true} : next(name, ctx)});
const { AssistantMessageComponent } = await import('@earendil-works/pi-coding-agent');
const { default: install } = await import(process.argv[1]);
const stock = globalThis.stock = {
  renderCall: args => ({render: () => [args.code]}),
  renderResult: result => ({render: () => [result.content[0].text]})
};
const events = {}, tools = {}, commands = {};
let resolve = (name, next) => next(), label, input;
await install({
  on(name, fn) { (events[name] ??= []).push(fn); }, events: {emit() {}}, registerEntryRenderer() {},
  registerCommand(name, cmd) { commands[name] = cmd; }, getAllTools: () => [],
  registerTool(tool) { tools[tool.name] = tool; }, registerToolRenderer(fn) { resolve = fn; },
});
const ui = {
  setHiddenThinkingLabel(value) { label = value; }, onTerminalInput(fn) { input = fn; },
  setWorkingVisible() {}, setStatus() {}, setToolsExpanded() {}, getToolsExpanded: () => false,
  getEditorText: () => '/export',
};
async function start(reason) {
  for (const fn of events.session_start) await fn({reason}, {ui});
}
const toggle = () => commands.calm.handler('', {ui});
const renderer = name => resolve(name, () => tools[name] ?? stock);
function rows(tool, isError = false, calls = []) {
  const ctx = {state:{}, isError}, args = {code:'script'};
  const result = {content:[{type:'text', text:'saída'}], details:{calls}};
  const call = tool.renderCall(args, {}, ctx);
  const output = tool.renderResult(result, {}, {}, ctx);
  return [...call.render(80), ...output.render(80)];
}
await start('startup');
"""


class Calm(unittest.TestCase):
    def executar(self, teste, preferencia=None, worker=None):
        with tempfile.TemporaryDirectory() as pasta:
            repo, estado = Path(pasta, "repo"), Path(pasta, "estado")
            repo.mkdir()
            estado.mkdir()
            local = estado if worker else Path(pasta)
            entrada = EXTENSAO.with_name("crew-state.ts") if worker else EXTENSAO
            if worker == "home-repo":
                (repo / "scripts").mkdir()
                (repo / "scripts/crew.py").touch()
            if preferencia is not None:
                (local / "calm").write_text(preferencia, encoding="utf-8")
            feito = subprocess.run(
                ["node", "--input-type=module", "-e", PI + teste, entrada.as_uri(), (preferencia or "").strip()],
                cwd=repo,
                env=dict(
                    os.environ, HERDR_ENV="0", TIME_STATE_FILE=str(estado / "state.json"), FM_CONFIG_OVERRIDE=pasta
                ),
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertEqual(feito.returncode, 0, feito.stderr)
            if worker == "externo":
                self.assertEqual((estado / "calm").read_text(encoding="utf-8").strip(), "off")
                self.assertTrue((estado / "state.json").exists())
                self.assertFalse(Path(pasta, "calm").exists())
                self.assertEqual(list(repo.iterdir()), [])

    def test_worker_em_outro_repo_guarda_off_no_estado_e_respeita_ao_retomar(self):
        for valor in (None, "off"):
            with self.subTest(valor=valor):
                self.executar(
                    """
const visible = process.argv[2] === "off";
assert.ok(commands.calm);
assert.deepEqual(rows(renderer('codemode')), visible ? ['script','saída'] : []);
if (!visible) await toggle();
""",
                    valor,
                    worker="externo",
                )

    def test_crew_state_no_home_repo_nao_registra_o_calm_de_novo(self):
        self.executar("assert.equal(commands.calm, undefined);", worker="home-repo")

    def test_codemode_recolhe_sem_trocar_a_ferramenta_e_reaparece_ao_desligar(self):
        self.executar(
            """
const tool = renderer('codemode');
assert.deepEqual(rows(tool, false, [{status:'ok'}]), []);
assert.equal(tool.renderShell, 'self');
assert.deepEqual(Object.keys(tools), []);
assert.equal(renderer('outra'), stock);
for (const name of nativas) assert.deepEqual(rows(renderer(name.toLowerCase())), []);
for (const partial of [undefined, {renderCall:stock.renderCall}, {renderResult:stock.renderResult}]) {
  assert.equal(resolve('codemode', () => partial), partial);
}
await toggle();
assert.deepEqual(rows(tool), ['script','saída']);
const ctx = {state:{}, outputPad:3}, args = {code:'teste'};
assert.equal(tool.renderCall(args, {}, ctx).pad, 3);
const self = resolve('bash', () => ({...stock, renderShell:'self'}));
assert.equal(self.renderCall(args, {}, ctx).pad, undefined);
assert.deepEqual(rows(self), ['script','saída']);
await toggle();
assert.deepEqual(rows(tool), []);
input('Enter');
assert.deepEqual(rows(tool), ['script','saída']);
""",
            "on",
        )

    def test_erros_do_script_das_chamadas_internas_e_das_nativas_continuam_visiveis(self):
        self.executar(
            """
for (const name of ['codemode','bash']) {
  assert.deepEqual(rows(renderer(name), true), ['script','saída']);
}
assert.deepEqual(rows(renderer('codemode'), false, [{status:'running'}]), []);
assert.deepEqual(rows(renderer('bash'), false, [{status:'error'}]), []);
assert.deepEqual(renderer('codemode').renderResult({content:[]}, {}, {}, {state:{}}).render(80), []);
for (const status of ['error','cancelled']) {
  assert.ok(rows(renderer('codemode'), false, [{status}]).includes('saída'));
}
""",
            "on",
        )

    def test_recolhe_raciocinio_e_nota_mas_nao_pergunta_texto_substantivo_ou_resposta(self):
        self.executar(
            r"""
const row = new AssistantMessageComponent();
row.hiddenThinkingLabel = label;
row.hideThinkingBlock = false;
const thought = {type:'thinking', thinking:'interno'};
const note = {type:'text', text:'Multiplicando 17 por 23.'};
const question = {type:'text', text:'Posso publicar? Se preferir, aguardo.'};
const block = {type:'text', text:'Parte 1\nParte 2'};
const call = {type:'toolCall', name:'codemode'};
const failure = {type:'text', text:'Erro: o arquivo não abriu.'};
const message = {stopReason:'toolUse', content:[thought,note,question,block,failure,call]};
row.updateContent(message);
assert.deepEqual(row.drawn, [question,block,failure,call]);
assert.equal(row.lastMessage, message);
assert.equal(message.content.length, 6);
row.updateContent({stopReason:'stop', content:[thought]});
assert.deepEqual(row.drawn, []);
row.updateContent({stopReason:'length', content:[note,call]});
assert.deepEqual(row.drawn, [call]);
row.updateContent({stopReason:'length', content:[note]});
assert.deepEqual(row.drawn, [note]);
row.updateContent({stopReason:'aborted', content:[note,call]});
assert.deepEqual(row.drawn, [note,call]);
const limit = {type:'text', text:'x'.repeat(240)};
const short = {type:'text', text:'x'.repeat(239)+' '};
const error = {type:'text', text:'  FALHA: teste'};
const working = {type:'text', text:'Investigando erro.'};
row.updateContent({stopReason:'toolUse', content:[limit,short,error,working,call]});
assert.deepEqual(row.drawn, [limit,error,call]);
for (const stopReason of ['stop','error','aborted']) {
  row.updateContent({stopReason, content:[thought,note]});
  assert.deepEqual(row.drawn, [note]);
}
await toggle();
row.updateContent(message);
assert.deepEqual(row.drawn, message.content);
""",
            "on",
        )

    def test_pasta_nova_e_retomada_so_desligam_com_off(self):
        for valor in (None, "max", "", "off\n"):
            with self.subTest(valor=valor):
                self.executar(
                    """
const off = process.argv[2] === 'off';
const visible = ['script','saída'];
for (const name of ['bash','codemode']) assert.deepEqual(rows(renderer(name)), off ? visible : []);
await toggle();
await start('switch');
for (const name of ['bash','codemode']) assert.deepEqual(rows(renderer(name)), off ? [] : visible);
""",
                    valor,
                )
