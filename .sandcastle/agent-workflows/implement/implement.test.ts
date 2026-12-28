import { afterEach, expect, it, vi } from "vitest";

const { run } = vi.hoisted(() => ({ run: vi.fn<typeof import("@ai-hero/sandcastle").run>() }));

vi.mock("@ai-hero/sandcastle", async (original) => ({
  ...(await original<typeof import("@ai-hero/sandcastle")>()),
  run,
}));
vi.mock("@ai-hero/sandcastle/sandboxes/no-sandbox", () => ({ noSandbox: vi.fn() }));

afterEach(() => vi.unstubAllEnvs());

it("passes Sonnet and low effort to the issue implementation command", async () => {
  vi.stubEnv("GITHUB_REPOSITORY", "itsfromvinicius/home-repo");
  vi.stubEnv("CLAUDE_CODE_OAUTH_TOKEN", "test-token");
  vi.stubEnv("BASE_REF", "main");
  await import("./implement");
  expect(run).toHaveBeenCalledTimes(1);
  const [{ agent }] = run.mock.calls[0]!;
  const { command } = agent.buildPrintCommand({ prompt: "test", dangerouslySkipPermissions: false });
  expect(command).toMatch(/ --model ['"]?claude-sonnet-5-6['"]?(?: |$)/);
  expect(command).toMatch(/ --effort low(?: |$)/);
});
