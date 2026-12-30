import { afterEach, expect, it, vi } from "vitest";

const { claudeCode, run } = vi.hoisted(() => ({ claudeCode: vi.fn(), run: vi.fn() }));

vi.mock("@ai-hero/sandcastle", () => ({ claudeCode, run }));
vi.mock("@ai-hero/sandcastle/sandboxes/no-sandbox", () => ({ noSandbox: vi.fn() }));

afterEach(() => vi.unstubAllEnvs());

it("gives the implementation agent the implementation model", async () => {
  vi.stubEnv("GITHUB_REPOSITORY", "itsfromvinicius/home-repo");
  vi.stubEnv("CLAUDE_CODE_OAUTH_TOKEN", "test-token");
  vi.stubEnv("BASE_REF", "main");
  claudeCode.mockImplementation((model: string) => model);
  await import("./implement");
  expect(run).toHaveBeenCalledWith(expect.objectContaining({ agent: "claude-sonnet-5-6" }));
  expect(run).toHaveBeenCalledWith(
    expect.objectContaining({ promptArgs: { BASE_REF: "main", VEDADAS: "`.githooks/`, `scripts/freios/`" } }),
  );
});
