import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const prompt = (agent: string) =>
  readFileSync(join(import.meta.dirname, "..", agent, "prompt.md"), "utf8").replace(/\s+/g, " ");
const ownerList = (text: string) => /The owner decides(?: only|:) (.*?)(?:would notice)/.exec(text)?.[1] ?? "";

const AREAS = [
  "money",
  "publishing",
  "secrets",
  "permissions",
  "action that cannot be undone",
  "merge rules",
  "product choice",
];

describe.each(["review", "implement", "implement-pr"])("%s prompt", (agent) => {
  it.each(AREAS)("leaves %s to the owner", (area) => {
    expect(ownerList(prompt(agent))).toContain(area);
  });

  it("settles a technical doubt by testing and records the decision", () => {
    expect(prompt(agent)).toMatch(/technical doubt by testing/);
    expect(prompt(agent)).toMatch(/Decidi X porque Y; para desfazer, Z/);
  });
});

describe("review prompt", () => {
  it.each(["money", "publishing", "secrets", "permissions", "irreversible changes", "merge rules"])(
    "answers sim for %s even if the author denies it",
    (area) => {
      const rule = /Set requiresHuman to "sim" for (.*?) even if the author denies them/.exec(prompt("review"))?.[1];
      expect(rule).toContain(area);
    },
  );

  it("keeps a protected proposal read-only, naming the section it skips", () => {
    const text = prompt("review");
    expect(text).toContain('skip "Fix everything a person does not have to decide" except its proofs');
    expect(text).toContain("## Fix everything a person does not have to decide");
    expect(text).toContain("In a protected proposal you apply nothing");
  });

  it("says that dúvida stops a protected pull request", () => {
    expect(prompt("review")).toMatch(/"dúvida" only when .*? it stops a protected pull request until a person answers/);
  });
});
