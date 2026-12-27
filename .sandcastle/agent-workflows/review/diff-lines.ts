const HUNK = /^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@/;
const NEW_FILE = "+++ b/";

const linesOf = (hunks: string[]): Set<number> => {
  const lines = new Set<number>();
  let next = 0;
  for (const line of hunks) {
    const hunk = line.match(HUNK);
    if (hunk) next = Number(hunk[1]);
    else if (line.startsWith("+") || line.startsWith(" ")) lines.add(next++);
  }
  return lines;
};

export const diffLines = (diff: string): Map<string, Set<number>> => {
  const files = new Map<string, Set<number>>();
  for (const section of diff.split(/^diff --git /m).slice(1)) {
    const lines = section.split("\n");
    const start = lines.findIndex((line) => line.startsWith("@@"));
    const header = start < 0 ? lines : lines.slice(0, start);
    const name = header.find((line) => line.startsWith(NEW_FILE));
    if (name) files.set(name.slice(NEW_FILE.length), start < 0 ? new Set() : linesOf(lines.slice(start)));
  }
  return files;
};
