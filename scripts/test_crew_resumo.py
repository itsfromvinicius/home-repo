import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

from scripts.crew_pasta import pasta_temporaria

RAIZ = Path(__file__).resolve().parents[1]
ESTADO = RAIZ / ".pi/extensions/crew-state.ts"
RESUMO = RAIZ / ".pi/extensions/lib/crew-resumo.ts"
SONNET = "claude-bridge/claude-sonnet-5-6"
ASTRA = "openai/gpt-6.3-astra"
FORMATO = """## Ordens do dono
Entregar o rascunho
## Limites
Nada publica sem o sim
## Pendências
Revisar
## Commits
abc1234
## Caminhos
src/a.ts
## Retomada
Confirmar o head"""

ENSAIO = r"""
import { registerHooks } from 'node:module';
import { pathToFileURL } from 'node:url';
import * as fs from 'node:fs';
const [arquivo, lib, pasta] = process.argv.slice(1);
const { formato, sonnet, astra } = JSON.parse(fs.readFileSync(0, 'utf8'));
const sdk = 'export const convertToLlm = m => m.map(x => x.fala); export const serializeConversation = m => m.join(" + ");';
registerHooks({resolve: (nome, ctx, seguir) => nome === '@earendil-works/pi-coding-agent'
  ? { shortCircuit: true, url: 'data:text/javascript,' + encodeURIComponent(sdk) } : seguir(nome, ctx)});
const {default: estado} = await import(pathToFileURL(arquivo));
const {resumoBarato} = await import(pathToFileURL(lib));
const opus = 'claude-bridge/claude-opus-5-6';
const modelo = nome => ({provider: nome.split('/')[0], id: nome.split('/')[1]});
const chave = pasta + '/_chief/resumos.json';
fs.mkdirSync(pasta + '/_chief');
fs.mkdirSync(pasta + '/scripts');
fs.writeFileSync(pasta + '/scripts/crew.py', '');
const ligar = mapa => fs.writeFileSync(chave, JSON.stringify(mapa));
const casos = {};
const worker = 'home-prova';
const completa = formato + '\nFIM DO RESUMO';
let prazo;
const timeout = AbortSignal.timeout;
AbortSignal.timeout = ms => { prazo = ms; return timeout(ms); };
async function abrir(agente, modo='tui') {
  const h = {};
  if (agente === worker) {
    process.env.TIME_STATE_FILE = pasta + '/' + agente + '/state.json';
    process.env.TIME_AGENT_NAME = agente;
  } else {
    delete process.env.TIME_STATE_FILE;
    delete process.env.TIME_AGENT_NAME;
    process.env.HERDR_ENV = '1';
    process.env.HERDR_PANE_ID = 'teste';
    process.env.CREW_HERDR_BIN = 'binario-inexistente';
  }
  estado({on: (nome, handler) => {h[nome] = handler;}});
  await h.session_start({}, {mode: modo, cwd: pasta, sessionManager: {getSessionId: () => agente}});
  return async (caso, op = {}) => {
    const sinal = new AbortController();
    const chamadas = [];
    const registro = {
      find: (provider, id) => op.ausente ? undefined : {provider, id},
      hasConfiguredAuth: () => !op.semLogin,
      streamSimple: (m, pedido, config) => {
        chamadas.push({m, pedido, config, prazo});
        return {result: async () => {
          if (op.falha) throw Error('conexão interrompida');
          if (op.cancelar) sinal.abort();
          if (op.preso) return new Promise(() => {});
          const content = [{type:'thinking', thinking:'não vai'}, {type:'text', text: op.texto ?? completa}];
          return {stopReason: op.fim ?? 'stop', content, usage: {input: 100, output: op.tokens ?? 4000}};
        }};
      },
    };
    const ctx = {modelRegistry: registro, model: modelo(op.origem ?? opus)};
    const evento = {signal: sinal.signal, customInstructions: op.foco, preparation: {
      firstKeptEntryId: 'guardar', tokensBefore: 151928, previousSummary: op.anterior,
      messagesToSummarize: [{fala:'histórico'}], turnPrefixMessages: op.inteira ? [] : [{fala:'volta interrompida'}],
    }};
    if (op.abortado) sinal.abort();
    const feito = await h.session_before_compact(evento, ctx);
    if (op.duplo) await resumoBarato(evento, ctx, process.env.TIME_STATE_FILE, agente);
    casos[caso] = {chamadas, feito: feito ?? null, abortou: chamadas[0]?.config.signal.aborted};
  };
}
const rodar = await abrir(worker);
await rodar('sem arquivo');
fs.writeFileSync(chave, '{');
await rodar('ilegível');
ligar({'*': sonnet, 'chief': astra, 'home-prova-2': sonnet});
await rodar('outro');
ligar({[worker]: 'privado/qualquer'});
await rodar('não permitido');
ligar({[worker]: sonnet});
await rodar('válido', {anterior:'limite anterior', foco:'priorize prazos', duplo:true});
await rodar('outra conversa', {origem:astra, inteira:true});
await rodar('mesmo sonnet', {origem:sonnet});
await rodar('barato', {origem:'claude-bridge/claude-haiku-5-6'});
await rodar('sem modelo', {ausente:true});
await rodar('sem login', {semLogin:true});
await rodar('abortado', {abortado:true});
await rodar('cancelado', {cancelar:true});
await rodar('não respondeu', {cancelar:true, preso:true});
await rodar('exceção', {falha:true});
for(const fim of ['length','aborted','error','toolUse']) await rodar(fim, {fim});
await rodar('grande', {tokens:4001});
await rodar('sem contagem', {tokens:0});
await rodar('letras demais', {texto:completa.replace('Revisar', 'x'.repeat(16000))});
await rodar('vazio', {texto:''});
await rodar('sem fim', {texto:formato});
await rodar('sem seção', {texto:completa.replace('## Commits\nabc1234\n','')});
await rodar('seção vazia', {texto:completa.replace('abc1234','  ')});
await rodar('fora de ordem', {texto:completa.replace('## Limites','## Caminhos')});
await rodar('extra', {texto:'antes\n'+completa});
ligar({[worker]:astra, chief:sonnet});
await rodar('astra', {origem:sonnet});
await rodar('astra do opus');
await rodar('mesmo astra', {origem:astra});
await rodar('origem desconhecida', {origem:'outro/algum'});
fs.unlinkSync(chave);
await rodar('desligado');
ligar({[worker]:astra, chief:sonnet});
await (await abrir(worker, 'json'))('fora do painel');
const chief = await abrir('chief');
await chief('chief', {tokens:16000});
await chief('chief grande', {tokens:16001});
fs.writeFileSync(pasta+'/_chief/chief.troca.json', '{}');
await chief('troca');
console.log(JSON.stringify(casos));
"""


@unittest.skipUnless(shutil.which("node"), "precisa de Node")
class ResumoDoContexto(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        caso = unittest.TestCase()
        cls.addClassCleanup(caso.doCleanups)
        pasta = pasta_temporaria(caso, "crew-resumo-")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CREW_", "TIME_", "HERDR_"))}
        env.update(CREW_STATE_DIR=pasta, TMPDIR=pasta, TEMP=pasta, TMP=pasta)
        feito = subprocess.run(
            ["node", "--input-type=module", "-e", ENSAIO, str(ESTADO), str(RESUMO), pasta],
            env=env,
            input=json.dumps(dict(formato=FORMATO, sonnet=SONNET, astra=ASTRA)),
            capture_output=True,
            encoding="utf-8",
            timeout=30,
        )
        if feito.returncode:
            raise AssertionError(feito.stderr)
        cls.casos = json.loads(feito.stdout)

    def test_so_tenta_com_a_chave_exata_e_rele_em_cada_resumo(self):
        for nome in (
            "sem arquivo",
            "ilegível",
            "outro",
            "não permitido",
            "desligado",
            "fora do painel",
            "troca",
            "sem modelo",
            "sem login",
            "abortado",
            "mesmo sonnet",
            "mesmo astra",
            "barato",
            "origem desconhecida",
        ):
            with self.subTest(nome):
                self.assertEqual(self.casos[nome], {"chamadas": [], "feito": None})

    def test_uma_chamada_isolada_com_o_estado_anterior_e_a_volta_interrompida(self):
        (chamada,) = self.casos["válido"]["chamadas"]
        self.assertEqual(chamada["prazo"], 180000)
        config, pedido = chamada["config"], chamada["pedido"]
        self.assertEqual((config["maxTokens"], config["reasoning"], config["cacheRetention"]), (4000, "low", "none"))
        (outra,) = self.casos["outra conversa"]["chamadas"]
        self.assertTrue(config["sessionId"])
        self.assertNotEqual(config["sessionId"], outra["config"]["sessionId"])
        (mensagem,) = pedido["messages"]
        self.assertEqual(mensagem["role"], "user")
        self.assertEqual(
            mensagem["content"],
            [
                dict(
                    type="text",
                    text="Foco adicional: priorize prazos\nEstado anterior:\nlimite anterior\nTrecho novo:\nhistórico + volta interrompida",
                )
            ],
        )
        self.assertEqual(
            outra["pedido"]["messages"][0]["content"][0]["text"],
            "Foco adicional: \nEstado anterior:\n\nTrecho novo:\nhistórico",
        )
        for trecho in (
            "ordens vigentes",
            "Nunca deduza um sim",
            "máximo 4000 tokens",
            "## Commits\n## Caminhos",
            "FIM DO RESUMO",
        ):
            self.assertIn(trecho, pedido["systemPrompt"])

    def test_preserva_o_corte_e_conta_o_uso_do_modelo_escolhido(self):
        for nome, modelo in (
            ("válido", SONNET),
            ("outra conversa", SONNET),
            ("chief", SONNET),
            ("astra", ASTRA),
            ("astra do opus", ASTRA),
        ):
            with self.subTest(nome):
                (chamada,) = self.casos[nome]["chamadas"]
                teto = 16000 if nome == "chief" else 4000
                self.assertEqual(chamada["config"]["maxTokens"], teto)
                self.assertEqual(chamada["m"], dict(zip(("provider", "id"), modelo.split("/"), strict=True)))
                self.assertEqual(
                    self.casos[nome]["feito"],
                    dict(
                        compaction=dict(
                            summary=FORMATO,
                            firstKeptEntryId="guardar",
                            tokensBefore=151928,
                            usage=dict(input=100, output=teto),
                            details=dict(modelo=modelo, teto=teto),
                        )
                    ),
                )

    def test_falha_ou_texto_parcial_devolve_o_resumo_ao_pi_sem_cancelar(self):
        for nome in (
            "cancelado",
            "não respondeu",
            "exceção",
            "length",
            "aborted",
            "error",
            "toolUse",
            "grande",
            "sem contagem",
            "letras demais",
            "vazio",
            "sem fim",
            "sem seção",
            "seção vazia",
            "fora de ordem",
            "extra",
            "chief grande",
        ):
            with self.subTest(nome):
                self.assertEqual(len(self.casos[nome]["chamadas"]), 1)
                self.assertIsNone(self.casos[nome]["feito"])
        self.assertTrue(self.casos["cancelado"]["abortou"])
