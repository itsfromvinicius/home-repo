import { expect, it, vi } from "vitest";

const { run, writeJson, extract, writeFileSync } = vi.hoisted(() => ({
  run: vi.fn(),
  writeJson: vi.fn(),
  extract: vi.fn(),
  writeFileSync: vi.fn(),
}));

vi.mock("@ai-hero/sandcastle", () => ({ run, Output: { object: vi.fn() } }));
vi.mock("@ai-hero/sandcastle/sandboxes/no-sandbox", () => ({ noSandbox: vi.fn() }));
vi.mock("../shared/common", () => ({
  required: (name: string) => ({ PR_NUMBER: "7", BRANCH: "agent/issue-5-9", BASE_REF: "main" })[name],
  claudeAgent: () => "fake",
  idleTimeoutSeconds: 30,
  writeJson,
  scriptsNote: () => "`git rm --cached`",
}));
vi.mock("../shared/run-with-extraction", () => ({ runWithExtraction: extract }));
vi.mock("node:child_process", () => ({ execFileSync: () => "" }));
vi.mock("node:fs", () => ({ existsSync: () => false, writeFileSync }));

it("keeps off-diff findings for the trusted job even when no inline comment can be posted", async () => {
  const finding = { axis: "spec", path: "x.py", line: 7, title: "Not called", body: "Ticket requires the call." };
  const results = { standards: "PASS", spec: "CHANGES REQUESTED", risk: "MÉDIA" };
  extract.mockResolvedValue({ output: { ...results, comments: [finding] } });
  await import("./review");
  expect(writeJson).toHaveBeenCalledWith("review-findings.json", { ...results, findings: [finding] });
  expect(writeJson).toHaveBeenCalledWith("review-comments.json", expect.objectContaining({ comments: [] }));
});

it("writes the owner's question in the verdict and in the findings", async () => {
  vi.resetModules();
  const ownerDecision = { area: "dinheiro", question: "Posso gastar R$ 50?", recommendation: "Não gastar." };
  extract.mockResolvedValue({ output: { requiresHuman: "sim", ownerDecision, comments: [] } });
  await import("./review");
  expect(writeFileSync).toHaveBeenLastCalledWith(
    "/tmp/review-verdict.md",
    expect.stringContaining("**dinheiro:** Posso gastar R$ 50?\n\nRecomendo: Não gastar."),
  );
  expect(writeJson).toHaveBeenCalledWith("review-findings.json", expect.objectContaining({ ownerDecision }));
});
