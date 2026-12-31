import { expect, it } from "vitest";
import { scriptsNote } from "./common";

it("tells the agent how to change scripts/ without going around a rule", () => {
  expect(scriptsNote().replaceAll("\n", " ")).toBe(
    'In this job the shell cannot write under `scripts/` ("Read-only file system"). ' +
      "That is expected, and never a reason to give up or to refuse: create and change those files " +
      "with the Edit and Write tools, and commit as usual. A formatter or `git checkout` cannot write " +
      "there either, so apply the change with Edit. To delete or rename a file there, use " +
      "`git rm --cached` on the old path, without editing the old file first; the leftover copy is " +
      "expected and the workflow removes it. This covers only files your task already lets you change. " +
      "It is no way around a rule: whatever the tool, leave `.githooks/`, `scripts/freios/`, `.github/`, " +
      "`.claude/` and anything else this prompt forbids untouched.",
  );
});
