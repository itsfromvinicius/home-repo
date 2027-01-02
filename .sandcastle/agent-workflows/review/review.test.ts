import { expect, it, vi } from "vitest";

const { run, writeJson, extract, writeFileSync, python } = vi.hoisted(() => ({
  run: vi.fn(),
  python: vi.fn((command: string): string =>
    command === "python3" ? '{"incomplete":null,"section":"## Funciona"}' : "",
  ),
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
vi.mock("node:child_process", () => ({ execFileSync: python }));
vi.mock("node:fs", () => ({ existsSync: () => false, writeFileSync }));

it("keeps off-diff findings for the trusted job even when no inline comment can be posted", async () => {
  const finding = { axis: "spec", path: "x.py", line: 7, title: "Not called", body: "Ticket requires the call." };
  const works = { answer: "sim" };
  const results = { standards: "PASS", spec: "CHANGES REQUESTED", risk: "MÉDIA", works };
  extract.mockResolvedValue({ output: { ...results, comments: [finding] } });
  await import("./review");
  const answered = { ...results, works: { ...works, incomplete: "" } };
  expect(writeJson).toHaveBeenCalledWith("review-findings.json", { ...answered, findings: [finding] });
  expect(writeJson).toHaveBeenCalledWith("review-comments.json", expect.objectContaining({ comments: [] }));
});

it("writes the owner's question in the verdict and in the findings", async () => {
  vi.resetModules();
  const ownerDecision = { area: "dinheiro", question: "Posso gastar R$ 50?", recommendation: "Não gastar." };
  extract.mockResolvedValue({
    output: { requiresHuman: "sim", ownerDecision, works: { answer: "sim" }, comments: [] },
  });
  await import("./review");
  expect(writeFileSync).toHaveBeenLastCalledWith(
    "/tmp/review-verdict.md",
    expect.stringContaining("**dinheiro:** Posso gastar R$ 50?\n\nRecomendo: Não gastar."),
  );
  expect(writeJson).toHaveBeenCalledWith("review-findings.json", expect.objectContaining({ ownerDecision }));
});

it.each([
  [null, ""],
  ["still empty", "still empty"],
])("returns an incomplete answer to the same session once: then %s", async (second, kept) => {
  vi.resetModules();
  extract.mockReset();
  const answer = (result: string) => ({ output: { works: { answer: "sim", result }, comments: [] } });
  extract.mockResolvedValueOnce({ ...answer(""), iterations: [{ sessionId: "s-1" }] });
  extract.mockResolvedValueOnce(answer("done"));
  const said = (incomplete: string | null) => JSON.stringify({ incomplete, section: `## ${incomplete}` });
  python.mockImplementationOnce(() => said("no result"));
  python.mockImplementationOnce(() => said(second));
  await import("./review");
  expect(extract).toHaveBeenCalledTimes(2);
  expect(extract.mock.calls[1][0]).toMatchObject({ resumeSession: "s-1" });
  expect(extract.mock.calls[1][0].prompt).toContain("no result");
  expect(extract.mock.calls[1][0].promptFile).toBeUndefined();
  expect(writeJson).toHaveBeenCalledWith("review-findings.json", {
    works: { answer: "sim", result: "done", incomplete: kept },
    findings: [],
  });
});
