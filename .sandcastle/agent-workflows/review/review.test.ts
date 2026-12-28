import { afterEach, expect, it, vi } from "vitest";

const { writeJson, extract } = vi.hoisted(() => ({ writeJson: vi.fn(), extract: vi.fn() }));

vi.mock("@ai-hero/sandcastle/sandboxes/no-sandbox", () => ({ noSandbox: vi.fn() }));
vi.mock("../shared/common", async (original) => ({
  ...(await original<typeof import("../shared/common")>()),
  writeJson,
}));
vi.mock("../shared/run-with-extraction", () => ({ runWithExtraction: extract }));
vi.mock("node:child_process", () => ({ execFileSync: () => "" }));
vi.mock("node:fs", () => ({ existsSync: () => false, writeFileSync: vi.fn() }));

afterEach(() => vi.unstubAllEnvs());

it("runs Opus at low effort and keeps off-diff findings for the trusted job", async () => {
  vi.stubEnv("GITHUB_REPOSITORY", "itsfromvinicius/home-repo");
  vi.stubEnv("CLAUDE_CODE_OAUTH_TOKEN", "test-token");
  vi.stubEnv("PR_NUMBER", "7");
  vi.stubEnv("BRANCH", "agent/issue-5-9");
  vi.stubEnv("BASE_REF", "main");
  const finding = { axis: "spec", path: "x.py", line: 7, title: "Not called", body: "Ticket requires the call." };
  const results = { standards: "PASS", spec: "CHANGES REQUESTED", risk: "MÉDIA" };
  extract.mockResolvedValue({ output: { ...results, comments: [finding] } });
  await import("./review");
  expect(extract).toHaveBeenCalledTimes(1);
  const [{ agent }] = extract.mock.calls[0]!;
  const { command } = agent.buildPrintCommand({ prompt: "test", dangerouslySkipPermissions: false });
  expect(command).toMatch(/ --model ['"]?claude-opus-5-6['"]?(?: |$)/);
  expect(command).toMatch(/ --effort low(?: |$)/);
  expect(writeJson).toHaveBeenCalledWith("review-findings.json", { ...results, findings: [finding] });
  expect(writeJson).toHaveBeenCalledWith("review-comments.json", expect.objectContaining({ comments: [] }));
});
