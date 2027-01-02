import {
  existsSync,
  lstatSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  rmSync,
  symlinkSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const { claudeCode, run } = vi.hoisted(() => ({ claudeCode: vi.fn(), run: vi.fn() }));

vi.mock("node:child_process", () => ({ execFileSync: () => "null" }));
vi.mock("@ai-hero/sandcastle", () => ({ claudeCode, run }));
vi.mock("@ai-hero/sandcastle/sandboxes/no-sandbox", () => ({ noSandbox: vi.fn() }));

beforeEach(() => {
  vi.resetModules();
  vi.stubEnv("GITHUB_REPOSITORY", "itsfromvinicius/home-repo");
  vi.stubEnv("CLAUDE_CODE_OAUTH_TOKEN", "test-token");
  vi.stubEnv("BASE_REF", "main");
  vi.stubEnv("FLUXOS_ABERTOS", "");
  claudeCode.mockReturnValue({ parseStreamLine: (line: string) => [JSON.parse(line)] });
});

afterEach(() => vi.unstubAllEnvs());

const finishWith = (result: string, seen: (string | undefined)[] = []) =>
  run.mockImplementation(async ({ agent }) => {
    seen.push(process.env.OUTPUT_DIR);
    agent.parseStreamLine(JSON.stringify({ type: "result", result }));
  });

it("gives the implementation agent the implementation model", async () => {
  const dir = mkdtempSync(join(tmpdir(), "relato-"));
  vi.stubEnv("OUTPUT_DIR", dir);
  run.mockImplementation(async ({ agent }) => {
    agent.parseStreamLine(JSON.stringify({ type: "text", text: "intermediário" }));
    agent.parseStreamLine(JSON.stringify({ type: "result", result: "resposta final" }));
  });
  try {
    await import("./implement");
    expect(readFileSync(join(dir, "relato.txt"), "utf8")).toBe("resposta final");
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
  expect(claudeCode).toHaveBeenCalledWith("claude-sonnet-5-6", expect.anything());
  expect(run).toHaveBeenCalledWith(
    expect.objectContaining({
      logging: { type: "stdout" },
      promptArgs: {
        BASE_REF: "main",
        SCRIPTS_NOTE: expect.stringContaining("Leave `.github/workflows/` and `.github/actions/` untouched"),
        PRAZO: expect.stringMatching(/^\d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC$/),
      },
    }),
  );
});

it.each(["file", "link", "folder"])("replaces a report left behind as a %s, without following it", async (kind) => {
  const dir = mkdtempSync(join(tmpdir(), "relato-"));
  const report = join(dir, "relato.txt");
  const other = join(dir, "other");
  writeFileSync(other, "intocado");
  if (kind === "link") symlinkSync(other, report);
  else if (kind === "folder") mkdirSync(join(report, "dentro"), { recursive: true });
  else writeFileSync(report, "velho");
  vi.stubEnv("OUTPUT_DIR", dir);
  finishWith("resposta final");
  try {
    await import("./implement");
    expect(readFileSync(report, "utf8")).toBe("resposta final");
    expect(lstatSync(report).isSymbolicLink()).toBe(false);
    expect(lstatSync(report).mode & 0o777).toBe(0o600);
    expect(readFileSync(other, "utf8")).toBe("intocado");
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

it("keeps the job's output directory away from the agent's commands", async () => {
  const dir = mkdtempSync(join(tmpdir(), "relato-"));
  vi.stubEnv("OUTPUT_DIR", dir);
  const seen: (string | undefined)[] = [];
  finishWith("resposta final", seen);
  try {
    await import("./implement");
    expect(seen).toEqual([undefined]);
    expect(readFileSync(join(dir, "relato.txt"), "utf8")).toBe("resposta final");
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

it("leaves no old report when the agent ends without one", async () => {
  const dir = mkdtempSync(join(tmpdir(), "relato-"));
  writeFileSync(join(dir, "relato.txt"), "velho");
  vi.stubEnv("OUTPUT_DIR", dir);
  finishWith("");
  try {
    await import("./implement");
    expect(existsSync(join(dir, "relato.txt"))).toBe(false);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});
