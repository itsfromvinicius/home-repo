import { afterEach, expect, it, vi } from "vitest";
import { scriptsNote } from "./common";

afterEach(() => vi.unstubAllEnvs());

it("scriptsNote: workflows stay closed until the environment opens them", () => {
  const closed = "Leave `.github/workflows/` and `.github/actions/` untouched";
  for (const [value, expected] of [
    ["sim", false],
    ["", true],
    ["nao", true],
  ] as const) {
    vi.stubEnv("FLUXOS_ABERTOS", value);
    expect(scriptsNote().includes(closed)).toBe(expected);
  }
});

it("scriptsNote: full text", () => {
  expect(scriptsNote().replaceAll("\n", " ")).toBe(
    'In this job the shell cannot write under `scripts/` ("Read-only file system"). ' +
      "That is expected, and never a reason to give up or to refuse: create and change those files " +
      "with the Edit and Write tools, and commit as usual. A formatter or `git checkout` cannot write " +
      "there either, so apply the change with Edit. To delete or rename a file there, use " +
      "`git rm --cached` on the old path, without editing the old file first; the leftover copy is " +
      "expected and the workflow removes it. It is no way around a rule: whatever the tool, " +
      "leave anything this prompt forbids untouched. Leave `.github/workflows/` and " +
      "`.github/actions/` untouched: they are still closed to the factory, and the whole " +
      "delivery is refused when a commit changes them.",
  );
});
