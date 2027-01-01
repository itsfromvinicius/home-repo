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
  "a new exception in `scripts/freios/excecoes.json`",
  "a changed number in `scripts/freios/limites.json`",
  "an unrequested skill",
  "product choice",
];

describe.each(["review", "implement", "implement-pr", "destrava"])("%s prompt", (agent) => {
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

  it("lets the reviewer fix any file, and sends only a serious fix to a second review", () => {
    const text = prompt("review");
    expect(text).toContain("## Fix everything a person does not have to decide");
    expect(text).toContain("You may fix any file, the factory's own included.");
    expect(text).toContain("Your verdict counts even when you fixed something.");
    expect(text).toContain("A second review happens only when you fixed a danger 5");
    expect(text).not.toMatch(/protected proposal/);
  });

  it("names the area for each case the standards reserve for the owner", () => {
    expect(prompt("review")).toMatch(/answer the merge rules area for a new exception in .*?, or a changed number in/);
    expect(prompt("review")).toContain("answer `skill novo` for an unrequested skill");
  });

  it("keeps the reviewer's own thresholds and rules outside the owner's list", () => {
    expect(prompt("review")).toMatch(/You decide the rest, and only what is outside that list: thresholds,/);
    expect(prompt("review")).toMatch(/which of two documented rules wins when neither is in that list/);
  });

  it("does not promise what dúvida does to the pull request", () => {
    expect(prompt("review")).toContain('Use "dúvida" only when you cannot tell whether');
    expect(prompt("review")).not.toMatch(/stops a protected pull request/);
  });
});
