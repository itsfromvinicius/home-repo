import { expect, it, vi } from "vitest";
import { measured, observe } from "./measurement";
import { claudeCode } from "@ai-hero/sandcastle";
import { mkdtempSync, readFileSync, rmSync } from "node:fs";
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

it("keeps the latest resumed total, counts distinct calls and never stores content", () => {
  const save = vi.fn();
  const read = observe(save);
  for (const text of [line("a", 3), line("a", 3), result(3), line("b", 9), line("c", 1), result(13)]) read(text);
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
