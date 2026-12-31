import { mkdtempSync, readFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, expect, it, vi } from "vitest";

const { claudeCode, run } = vi.hoisted(() => ({ claudeCode: vi.fn(), run: vi.fn() }));

vi.mock("@ai-hero/sandcastle", () => ({ claudeCode, run }));
vi.mock("@ai-hero/sandcastle/sandboxes/no-sandbox", () => ({ noSandbox: vi.fn() }));

afterEach(() => vi.unstubAllEnvs());

it("gives the implementation agent the implementation model", async () => {
  vi.stubEnv("GITHUB_REPOSITORY", "itsfromvinicius/home-repo");
  vi.stubEnv("CLAUDE_CODE_OAUTH_TOKEN", "test-token");
  vi.stubEnv("BASE_REF", "main");
  const dir = mkdtempSync(join(tmpdir(), "relato-"));
  vi.stubEnv("OUTPUT_DIR", dir);
  claudeCode.mockReturnValue({ parseStreamLine: (line: string) => [JSON.parse(line)] });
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
        VEDADAS: "`.githooks/`, `scripts/freios/`, `.github/`",
        SCRIPTS_NOTE: expect.stringContaining("leave `.githooks/`, `scripts/freios/`, `.github/`,\n`.claude/`"),
      },
    }),
  );
});
