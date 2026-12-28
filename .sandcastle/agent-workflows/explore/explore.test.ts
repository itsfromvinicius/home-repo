import { afterEach, expect, it, vi } from "vitest";

const { claudeCode, extract } = vi.hoisted(() => ({ claudeCode: vi.fn(), extract: vi.fn() }));

vi.mock("@ai-hero/sandcastle", () => ({ claudeCode, Output: { object: vi.fn() } }));
vi.mock("@ai-hero/sandcastle/sandboxes/no-sandbox", () => ({ noSandbox: vi.fn() }));
vi.mock("../shared/run-with-extraction", () => ({ runWithExtraction: extract }));
vi.mock("node:fs", () => ({ mkdirSync: vi.fn(), writeFileSync: vi.fn() }));

afterEach(() => vi.unstubAllEnvs());

it("gives the exploration agent the analysis model", async () => {
  vi.stubEnv("GITHUB_REPOSITORY", "itsfromvinicius/home-repo");
  vi.stubEnv("CLAUDE_CODE_OAUTH_TOKEN", "test-token");
  claudeCode.mockImplementation((model: string) => model);
  extract.mockResolvedValue({ output: {} });
  await import("./explore");
  expect(extract).toHaveBeenCalledWith(expect.objectContaining({ agent: "claude-opus-5-6" }));
});
