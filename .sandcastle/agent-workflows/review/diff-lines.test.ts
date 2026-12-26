import { describe, expect, it } from "vitest";
import { diffLines } from "./diff-lines";

const diff = (...lines: string[]) => lines.join("\n");
const read = (text: string) => [...diffLines(text)].map(([name, lines]) => [name, [...lines]]);

describe("diffLines", () => {
  it("counts added and context lines, and skips removed ones", () => {
    const text = diff(
      "diff --git a/a.py b/a.py",
      "--- a/a.py",
      "+++ b/a.py",
      "@@ -3,3 +3,3 @@ def x():",
      " same",
      "-old",
      "+new",
      " same",
      "@@ -20 +20,2 @@",
      "+one",
      "+two",
      "\\ No newline at end of file",
    );
    expect(read(text)).toEqual([["a.py", [3, 4, 5, 20, 21]]]);
  });

  it("keeps an added line that looks like a file header", () => {
    const text = diff(
      "diff --git a/a.md b/a.md",
      "--- a/a.md",
      "+++ b/a.md",
      "@@ -0,0 +1,2 @@",
      "+++ b/other.md",
      "+diff --git a/x b/x",
    );
    expect(read(text)).toEqual([["a.md", [1, 2]]]);
  });

  it("leaves out a deleted file and one with no text", () => {
    const text = diff(
      "diff --git a/gone.py b/gone.py",
      "--- a/gone.py",
      "+++ /dev/null",
      "@@ -1 +0,0 @@",
      "-x",
      "diff --git a/p.png b/p.png",
      "Binary files a/p.png and b/p.png differ",
      "diff --git a/b.py b/b.py",
      "--- a/b.py",
      "+++ b/b.py",
      "@@ -1 +1 @@",
      "+x",
    );
    expect(read(text)).toEqual([["b.py", [1]]]);
  });

  it("reads an empty diff as no files", () => {
    expect(read("")).toEqual([]);
  });
});
