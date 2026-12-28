import { execFileSync, spawnSync } from "node:child_process";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { criarMedicao, medirEtapa, observar } from "./medicao";

let pasta: string;
const arquivo = () => path.join(pasta, "medicao.json");
const ler = () => JSON.parse(fs.readFileSync(arquivo(), "utf8"));

beforeEach(() => {
  pasta = fs.mkdtempSync(path.join(os.tmpdir(), "medicao-"));
  vi.stubEnv("OUTPUT_DIR", pasta);
  vi.stubEnv("GITHUB_RUN_ID", "123");
  vi.stubEnv("GITHUB_RUN_ATTEMPT", "2");
  vi.stubEnv("PR_NUMBER", "");
  vi.stubEnv("ISSUE_NUMBER", "894");
});

afterEach(() => {
  vi.unstubAllEnvs();
  fs.rmSync(pasta, { recursive: true, force: true });
});

const linha = (value: object) => JSON.stringify(value);
const inicio = (sessao = "s1") =>
  linha({ type: "system", subtype: "init", session_id: sessao, model: "claude-sonnet-5-6", cwd: "/home/segredo" });
const uso = (input: number, escrito: number, lido: number) => ({
  input_tokens: input,
  cache_creation_input_tokens: escrito,
  cache_read_input_tokens: lido,
  output_tokens: 1,
});
const fala = (id: string, usage: object, pai: string | null = null) =>
  linha({
    type: "assistant",
    parent_tool_use_id: pai,
    message: { id, usage, content: [{ type: "text", text: "conversa secreta sk-ant-token" }] },
  });
const modelo = (input: number, output: number, escrito: number, lido: number) => ({
  inputTokens: input,
  outputTokens: output,
  cacheCreationInputTokens: escrito,
  cacheReadInputTokens: lido,
});
const fim = (campos: object) =>
  linha({ type: "result", subtype: "success", result: "código privado", session_id: "s1", ...campos });

const fluxo = [
  inicio(),
  fala("m1", uso(10, 100, 0)),
  fala("m1", uso(10, 100, 0)),
  fala("sub", uso(900, 900, 900), "toolu_1"),
  fala("m2", uso(5, 20, 400)),
  fala("m3", uso(2, 3, 200)),
  fim({
    duration_api_ms: 4000,
    modelUsage: { "claude-sonnet-5-6": modelo(17, 800, 123, 600), "claude-haiku-5-5": modelo(3, 200, 0, 0) },
  }),
];

const alimentar = (linhas: string[]) => {
  const medicao = criarMedicao("implementacao");
  linhas.forEach(medicao.linha);
  return medicao;
};

it("records identity, time, context and tokens of a complete stream", () => {
  alimentar(fluxo).encerrar("ok");
  const registro = ler();
  expect(registro).toMatchObject({
    schema: 1,
    etapa: "implementacao",
    tarefa: [894],
    tentativa: "123.2",
    estado: "ok",
    cobertura: "completa",
    modelo: "claude-sonnet-5-6",
    esforco: null,
  });
  expect(registro.versao).toBe(execFileSync("git", ["rev-parse", "HEAD"], { encoding: "utf8" }).trim());
  expect(registro.metricas).toMatchObject({
    fila_ms: null,
    preparo_ms: null,
    api_ms: 4000,
    chamadas: 4,
    contexto_inicial: 110,
    contexto_final: 205,
    contexto_pico: 425,
    entrada: 20,
    saida: 1000,
    cache_escrito: 123,
    cache_lido: 600,
    taxa_saida_militokens_s: 250000,
  });
  expect(registro.metricas.duracao_ms).toBeGreaterThanOrEqual(0);
});

it("writes only the closed list of fields, all of them known to the v1 contract", () => {
  alimentar(fluxo).encerrar("ok");
  const registro = ler();
  expect(Object.keys(registro).sort()).toEqual(
    "cobertura esforco estado etapa metricas modelo schema tarefa tentativa utc versao".split(" "),
  );
  const contrato = fs.readFileSync(
    path.resolve(import.meta.dirname, "../../../scripts/observabilidade/contrato.py"),
    "utf8",
  );
  for (const nome of [...Object.keys(registro.metricas), registro.etapa]) {
    expect(contrato).toMatch(new RegExp(`\\b${nome}\\b`));
  }
  expect(fs.readFileSync(arquivo(), "utf8")).not.toMatch(/secreta|privado|sk-ant|segredo|s1/);
});

it("does not add up a resumed session twice, since its result is cumulative", () => {
  alimentar([
    ...fluxo,
    inicio(),
    fala("m4", uso(1, 2, 500)),
    fim({ duration_api_ms: 5000, modelUsage: { a: modelo(21, 1100, 125, 1100) } }),
  ]).encerrar("ok");
  expect(ler().metricas).toMatchObject({
    entrada: 21,
    saida: 1100,
    cache_escrito: 125,
    cache_lido: 1100,
    api_ms: 5000,
    chamadas: 5,
    contexto_inicial: 110,
    contexto_final: 503,
    contexto_pico: 503,
  });
});

it("adds up separate sessions", () => {
  alimentar([
    ...fluxo,
    inicio("s2"),
    fim({ session_id: "s2", duration_api_ms: 1000, modelUsage: { a: modelo(1, 2, 3, 4) } }),
  ]).encerrar("ok");
  expect(ler().metricas).toMatchObject({ entrada: 21, saida: 1002, cache_escrito: 126, cache_lido: 604, api_ms: 5000 });
});

it("falls back to the main loop usage when the result has no per model usage", () => {
  const usage = uso(7, 8, 9);
  alimentar([inicio(), fim({ usage }), inicio(), fim({ usage })]).encerrar("ok");
  expect(ler().metricas).toMatchObject({ entrada: 14, saida: 2, cache_escrito: 16, cache_lido: 18, api_ms: null });
});

it.each([
  ["no result at all", []],
  ["a crash result with zeroed usage", [fim({ subtype: "error_during_execution", usage: uso(0, 0, 0) })]],
])("keeps what was seen and leaves the rest null after %s", (_name, resto) => {
  const zerado = resto.map((texto) => texto.replace('"output_tokens":1', '"output_tokens":0'));
  alimentar([inicio(), fala("m1", uso(10, 100, 0)), fala("m2", uso(5, 20, 400)), ...zerado]).encerrar("falha");
  const registro = ler();
  expect(registro).toMatchObject({ estado: "falha", cobertura: "parcial" });
  expect(registro.metricas).toMatchObject({
    entrada: 15,
    cache_escrito: 120,
    cache_lido: 400,
    saida: null,
    api_ms: null,
    taxa_saida_militokens_s: null,
    contexto_pico: 425,
  });
});

it("stays partial when a later call dies, even after an earlier one sent two results", () => {
  alimentar([...fluxo, fim({}), inicio(), fala("m9", uso(1, 1, 1))]).encerrar("falha");
  expect(ler()).toMatchObject({ cobertura: "parcial", metricas: { saida: null, entrada: 18 } });
});

it("records missing readings as null, never zero", () => {
  vi.stubEnv("ISSUE_NUMBER", "");
  vi.stubEnv("GITHUB_RUN_ID", "");
  alimentar(["not json", "{broken", linha({ type: "assistant", message: {} })]).encerrar("ok");
  const registro = ler();
  expect(registro).toMatchObject({ tarefa: null, tentativa: null, modelo: null, cobertura: "ausente" });
  const { duracao_ms, ...resto } = registro.metricas;
  expect(Object.values(resto).every((value) => value === null)).toBe(true);
});

it("leaves a field null when one of its readings is missing", () => {
  const semCache = { input_tokens: 4, output_tokens: 1 };
  alimentar([
    inicio(),
    fala("m1", uso(10, 1, 1)),
    fala("m2", semCache),
    fim({ modelUsage: { a: { inputTokens: 14 } } }),
  ]).encerrar("ok");
  expect(ler().metricas).toMatchObject({
    entrada: 14,
    saida: null,
    cache_lido: null,
    contexto_inicial: 12,
    contexto_final: null,
    contexto_pico: null,
  });
});

it("drops a model name that is not a Claude model id", () => {
  alimentar([linha({ type: "system", subtype: "init", session_id: "s1", model: "/home/x" })]).encerrar("ok");
  expect(ler().modelo).toBeNull();
});

it("writes while the stream runs, so a killed job leaves an inconclusive record", () => {
  alimentar(fluxo.slice(0, 2));
  expect(ler()).toMatchObject({ estado: "inconclusivo", cobertura: "parcial", metricas: { chamadas: 1 } });
});

it("takes the batch of tickets when the run has no single one", () => {
  vi.stubEnv("ISSUE_NUMBER", "");
  const lote = path.join(pasta, "issues.json");
  fs.writeFileSync(lote, JSON.stringify([{ number: 3, body: "privado" }, { number: 5 }]));
  criarMedicao("exploracao", lote).encerrar("ok");
  expect(ler().tarefa).toEqual([3, 5]);
});

it("never breaks the task when the artifact cannot be written", () => {
  vi.stubEnv("OUTPUT_DIR", path.join(pasta, "arquivo"));
  fs.writeFileSync(path.join(pasta, "arquivo"), "");
  const aviso = vi.spyOn(console, "error").mockImplementation(() => {});
  expect(() => alimentar(fluxo).encerrar("ok")).not.toThrow();
  expect(aviso).toHaveBeenCalled();
  aviso.mockRestore();
});

it("observes the agent without changing what it parses", () => {
  const agent = { name: "claude-code", parseStreamLine: vi.fn((_line: string) => ["parsed"]) };
  const exit = vi.spyOn(process, "once").mockImplementation(() => process);
  medirEtapa("revisao");
  const observado = observar(agent, "low");
  expect(observado.parseStreamLine(inicio())).toEqual(["parsed"]);
  expect(ler()).toMatchObject({ etapa: "revisao", esforco: "low", modelo: "claude-sonnet-5-6" });
  expect(observar(undefined as unknown as typeof agent, "low")).toBeUndefined();
  exit.mockRestore();
});

it.each([
  ["", "ok"],
  ["throw new Error('agent died');", "falha"],
  ["process.exit(1);", "falha"],
])("closes the record when the process ends after '%s'", (saida, estado) => {
  const script = path.join(pasta, "etapa.mts");
  const modulo = path.join(import.meta.dirname, "medicao.ts");
  fs.writeFileSync(
    script,
    `import { medirEtapa } from ${JSON.stringify(modulo)};\nmedirEtapa("atualizacao");\n${saida}\n`,
  );
  const tsx = path.resolve(import.meta.dirname, "../../node_modules/.bin/tsx");
  spawnSync(tsx, [script], { env: { ...process.env, OUTPUT_DIR: pasta } });
  expect(ler()).toMatchObject({ etapa: "atualizacao", estado });
});

it("ignores other stream lines when deciding whether a call finished", () => {
  alimentar([...fluxo, linha({ type: "system", subtype: "status" }), linha({ type: "user" })]).encerrar("ok");
  expect(ler().cobertura).toBe("completa");
});

it("stays partial when a call died and a later one finished", () => {
  alimentar([inicio(), fala("m0", uso(1, 1, 1)), ...fluxo]).encerrar("ok");
  expect(ler().cobertura).toBe("parcial");
});

it("has a record on disk before the first stream line", () => {
  criarMedicao("revisao");
  expect(ler()).toMatchObject({ estado: "inconclusivo", cobertura: "ausente" });
});

it("creates the output folder", () => {
  vi.stubEnv("OUTPUT_DIR", path.join(pasta, "nova"));
  criarMedicao("revisao");
  expect(fs.existsSync(path.join(pasta, "nova", "medicao.json"))).toBe(true);
});

it("names the pull request before the ticket, and ignores the batch outside exploration", () => {
  const lote = path.join(pasta, "issues.json");
  fs.writeFileSync(lote, JSON.stringify([{ number: 3 }]));
  vi.stubEnv("PR_NUMBER", "7");
  criarMedicao("retrabalho", lote).encerrar("ok");
  expect(ler().tarefa).toEqual([7]);
  vi.stubEnv("PR_NUMBER", "");
  vi.stubEnv("ISSUE_NUMBER", "");
  criarMedicao("retrabalho", lote).encerrar("ok");
  expect(ler().tarefa).toBeNull();
});

it("drops text dressed up as a model id", () => {
  alimentar([linha({ type: "system", subtype: "init", session_id: "s1", model: "claude-sonnet-segredo" })]).encerrar(
    "ok",
  );
  expect(ler().modelo).toBeNull();
});
