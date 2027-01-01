import { expect, it, vi } from "vitest";
import { measured, observe } from "./measurement";
import { claudeCode } from "@ai-hero/sandcastle";
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const line = (id: string, n: number) =>
  JSON.stringify({
    type: "assistant",
    message: {
      id,
      model: "claude-sonnet-5-6",
      content: "private",
      usage: { input_tokens: n, cache_creation_input_tokens: 2, cache_read_input_tokens: 5 },
    },
  });
const result = (n: number) =>
  JSON.stringify({
    type: "result",
    session_id: "private",
    duration_api_ms: n * 100,
    modelUsage: {
      "claude-sonnet-5-6": {
        inputTokens: n,
        cacheCreationInputTokens: 0,
        cacheReadInputTokens: 5,
        outputTokens: n * 2,
      },
    },
  });

it("passes the original command and parsed events through the installed provider", () => {
  const dir = mkdtempSync(join(tmpdir(), "counters-"));
  const file = join(dir, "measurement.json");
  try {
    vi.stubEnv("FABRICA_MEDIDA", file);
    const original = claudeCode("claude-sonnet-5-6", { effort: "low" });
    const agent = measured(original);
    const options = { prompt: "private", dangerouslySkipPermissions: false };
    expect(agent.buildPrintCommand(options)).toEqual(original.buildPrintCommand(options));
    const input = line("first", 2);
    expect(agent.parseStreamLine(input)).toEqual(original.parseStreamLine(input));
    const saved = readFileSync(file, "utf8");
    expect(JSON.parse(saved)).toMatchObject({ esforco: "low", contexto_inicio: 9 });
    expect(saved).not.toContain("private");
  } finally {
    vi.unstubAllEnvs();
    rmSync(dir, { recursive: true, force: true });
  }
});

it("observes the workflow agent itself without recording its environment", async () => {
  const dir = mkdtempSync(join(tmpdir(), "workflow-"));
  const file = join(dir, "measurement.json");
  try {
    vi.stubEnv("FABRICA_MEDIDA", file);
    vi.stubEnv("CLAUDE_CODE_OAUTH_TOKEN", "private");
    const { claudeAgent } = await import("./common");
    claudeAgent("implementation").parseStreamLine(line("a", 1));
    expect(existsSync(file)).toBe(true);
    expect(JSON.parse(readFileSync(file, "utf8")).chamadas).toBe(1);
  } finally {
    vi.unstubAllEnvs();
    rmSync(dir, { recursive: true, force: true });
  }
});

it("ignores child messages and drops stale totals and unknown model names", () => {
  const save = vi.fn();
  const read = observe(save);
  read(line("a", 1));
  read(result(7));
  read(JSON.stringify({ ...JSON.parse(line("child", 100)), parent_tool_use_id: "tool" }));
  expect(save.mock.lastCall?.[0]).toMatchObject({ chamadas: 1, entrada: 7 });
  read(line("b", 2).replace("claude-sonnet-5-6", "private"));
  expect(save.mock.lastCall?.[0].entrada).toBeUndefined();
  expect(save.mock.lastCall?.[0].modelo).toBeUndefined();
  expect(save.mock.lastCall?.[0].contexto_pico).toBe(9);
});

it("keeps the latest resumed total, counts distinct calls and never stores content", () => {
  const save = vi.fn();
  const read = observe(save);
  for (const text of [line("a", 3), line("a", 80), result(3), line("b", 9), line("c", 1), result(13)]) read(text);
  expect(save.mock.lastCall?.[0]).toMatchObject({
    chamadas: 3,
    contexto_inicio: 10,
    contexto_pico: 16,
    contexto_fim: 8,
    entrada: 13,
    saida: 26,
    cache_escrito: 0,
    cache_lido: 5,
    modelo: "claude-sonnet-5-6",
  });
  expect(JSON.stringify(save.mock.calls)).not.toContain("private");
});

it("keeps missing readings distinct from zero and leaves the agent running on a bad sink", () => {
  const save = vi.fn();
  const read = observe(save);
  read("not json");
  read(line("a", 0));
  read(JSON.stringify({ type: "result", modelUsage: {} }));
  expect(save.mock.lastCall?.[0].saida).toBeUndefined();
  expect(() =>
    observe(() => {
      throw Error();
    })(line("b", 1)),
  ).not.toThrow();
});

const priced = (total_cost_usd?: unknown) => JSON.stringify({ ...JSON.parse(result(1)), total_cost_usd });
const cost = (...lines: string[]) => {
  const save = vi.fn();
  const read = observe(save);
  for (const text of lines) read(text);
  return save.mock.lastCall?.[0].tabela_microusd;
};

it("records the list price in whole micro-dollars and never as paid", () => {
  expect(cost(priced(2))).toBe(2_000_000);
  expect(cost(priced(0.1234567891))).toBe(123_457);
  const save = vi.fn();
  observe(save)(priced(1));
  expect(save.mock.lastCall?.[0]).not.toHaveProperty("pago_microusd");
});

it.each([undefined, null, -0.5, "1.5", true, 0, 0.0000001, 1e300])("keeps the price %s absent", (value) => {
  expect(cost(priced(value))).toBeUndefined();
});

it("takes the latest running total across the attempts of a resumed session", () => {
  expect(cost(priced(0.5), line("retry", 1), priced(0.75), priced(0.9))).toBe(900_000);
  expect(cost(priced(0.5), line("retry", 1))).toBeUndefined();
  expect(cost(priced(0.5), priced(0))).toBeUndefined();
});

const use = (id: string, name: string, call = "a") =>
  JSON.stringify({ type: "assistant", message: { id: call, content: [{ type: "tool_use", id, name }] } });
const done = (id: string) =>
  JSON.stringify({ type: "user", message: { content: [{ type: "tool_result", tool_use_id: id }] } });

it("adds up the time spent waiting for commands, counting parallel ones once", () => {
  vi.useFakeTimers();
  const save = vi.fn();
  const read = observe(save);
  const at = (seconds: number, text: string) => {
    vi.setSystemTime(seconds * 1000);
    read(text);
  };
  at(0, line("a", 1));
  expect(save.mock.lastCall?.[0].espera_ms).toBe(0);
  at(10, use("one", "Bash"));
  at(20, use("two", "Bash"));
  at(30, done("one"));
  at(40, done("two"));
  at(50, use("read", "Read"));
  at(90, done("read"));
  at(100, use("three", "Bash", "b"));
  at(105, done("three"));
  expect(save.mock.lastCall?.[0].espera_ms).toBe(35_000);
  vi.useRealTimers();
});
