import { afterEach, expect, it, vi } from "vitest";

const { claudeCode } = vi.hoisted(() => ({ claudeCode: vi.fn() }));

vi.mock("@ai-hero/sandcastle", () => ({ claudeCode }));

afterEach(() => vi.unstubAllEnvs());

it.each([
  ["itsfromvinicius/home-repo", "issueImplementation", "claude-sonnet-5-6", "low"],
  ["itsfromvinicius/home-repo", "implementation", "claude-sonnet-5-6", undefined],
  ["itsfromvinicius/home-repo", "review", "claude-opus-5-6", "low"],
  ["itsfromvinicius/home-repo", "analysis", "claude-opus-5-6", undefined],
  ["itsfromvinicius/fabrica-teste", "issueImplementation", "claude-sonnet-4-6", "low"],
  ["itsfromvinicius/fabrica-teste", "implementation", "claude-sonnet-4-6", "low"],
  ["itsfromvinicius/fabrica-teste", "review", "claude-sonnet-4-6", "low"],
  ["itsfromvinicius/fabrica-teste", "analysis", "claude-sonnet-4-6", "low"],
] as const)("uses the pinned model for %s / %s", async (repo, role, model, effort) => {
  vi.resetModules();
  claudeCode.mockClear();
  vi.stubEnv("GITHUB_REPOSITORY", repo);
  vi.stubEnv("CLAUDE_CODE_OAUTH_TOKEN", "test-token");
  const { claudeAgent } = await import("./common");
  claudeAgent(role);
  expect(claudeCode).toHaveBeenCalledExactlyOnceWith(model, {
    ...(effort ? { effort } : {}),
    env: { CLAUDE_CODE_OAUTH_TOKEN: "test-token", CLAUDE_CODE_SUBPROCESS_ENV_SCRUB: "1" },
  });
});
