import { expect, it, vi } from "vitest";

const { run, writeJson } = vi.hoisted(() => ({ run: vi.fn(), writeJson: vi.fn() }));

vi.mock("@ai-hero/sandcastle", () => ({ run, Output: { object: vi.fn() } }));
vi.mock("@ai-hero/sandcastle/sandboxes/no-sandbox", () => ({ noSandbox: vi.fn() }));
vi.mock("../shared/common", () => ({
  required: (name: string) => ({ PR_NUMBER: "7", BRANCH: "agent/issue-5-9", BASE_REF: "main" })[name],
  claudeAgent: () => "fake",
  idleTimeoutSeconds: 30,
  writeJson,
  scriptsNote: () => "`git rm --cached`",
}));

it("sends the existing branch and its base to the implementer", async () => {
  await import("./implement-pr");
  expect(run).toHaveBeenCalledWith(
    expect.objectContaining({
      name: "implement-pr",
      promptArgs: {
        PR_NUMBER: "7",
        BRANCH: "agent/issue-5-9",
        BASE_REF: "main",
        SCRIPTS_NOTE: expect.stringContaining("`git rm --cached`"),
      },
      promptFile: expect.stringMatching(/implement-pr[/\\]prompt\.md$/),
    }),
  );
});
