import { readFileSync } from "node:fs";
import { join } from "node:path";
import { afterEach, expect, it, vi } from "vitest";

const { claudeCode, run } = vi.hoisted(() => ({ claudeCode: vi.fn(), run: vi.fn() }));

vi.mock("node:child_process", () => ({ execFileSync: () => "null" }));
vi.mock("@ai-hero/sandcastle", () => ({ claudeCode, run }));
vi.mock("@ai-hero/sandcastle/sandboxes/no-sandbox", () => ({ noSandbox: vi.fn() }));

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllEnvs();
});

const workflow = join(import.meta.dirname, "../../../.github/workflows/agent-implement.yml");

it("tells the agent the UTC time at which the workflow ends the session", async () => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-12-31T23:50:07Z"));
  vi.stubEnv("CLAUDE_CODE_OAUTH_TOKEN", "test-token");
  vi.stubEnv("BASE_REF", "main");
  claudeCode.mockReturnValue({ parseStreamLine: () => [] });
  const limit = /timeout -k 15s (\d+)m \S+tsx \S+implement\/implement\.ts/.exec(readFileSync(workflow, "utf8"));
  const end = new Date(Date.now() + Number(limit?.[1]) * 60_000).toISOString();

  await import("./implement");

  const { promptFile, promptArgs } = run.mock.calls[0]![0];
  const prompt = readFileSync(promptFile, "utf8").replace(/\{\{(\w+)\}\}/g, (_, key) => promptArgs[key]);
  expect(prompt).toContain(`ends this session at ${end.slice(0, 16).replace("T", " ")} UTC`);
});
