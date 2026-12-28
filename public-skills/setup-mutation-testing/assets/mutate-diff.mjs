#!/usr/bin/env node
import { execFileSync, spawnSync } from "node:child_process";
import { existsSync, readFileSync, rmSync, statSync } from "node:fs";
import { dirname, join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const SOURCE = /\.(js|mjs|cjs|jsx|ts|mts|cts|tsx)$/;
const SKIP =
  /(^|\/)(node_modules|\.claude|\.agents|dist|build|coverage|tests?|__tests__|e2e)\/|\.(test|spec)\.|\.d\.[mc]?ts$|\.config\./;
const GLOB = /[*?{}[\]()!]/;
const REPORT = "reports/mutation/mutation.json";
const HUNK = /^@@ -\S+ \+(\d+)(?:,(\d+))? @@/;

const git = (...args) =>
  execFileSync("git", ["-c", "core.quotepath=off", ...args], { encoding: "utf8", maxBuffer: 1 << 28 });
const exists = (ref) => spawnSync("git", ["rev-parse", "--verify", "--quiet", ref]).status === 0;

const self = relative(process.cwd(), fileURLToPath(import.meta.url)).replaceAll("\\", "/");
const isSource = (name) => name !== self && SOURCE.test(name) && !SKIP.test(name);
const isFile = (name) => existsSync(name) && statSync(name).isFile();

function baseRef() {
  const asked = process.argv.indexOf("--base");
  if (asked > -1) return process.argv[asked + 1];
  const found = ["origin/HEAD", "origin/main", "origin/master", "main", "master"].find(exists);
  return found ?? "HEAD";
}

function diffHunks(base) {
  const options = [
    "-U0",
    "--relative",
    "--no-ext-diff",
    "--no-color",
    "--diff-filter=d",
    "--src-prefix=a/",
    "--dst-prefix=b/",
  ];
  const found = [];
  let file;
  let inHeader = false;
  for (const line of git("diff", ...options, base, "--").split("\n")) {
    if (line.startsWith("diff --git ")) [file, inHeader] = [undefined, true];
    else if (inHeader && line.startsWith("+++ b/")) file = line.slice(6).replace(/\t$/, "");
    const hunk = HUNK.exec(line);
    if (!hunk) continue;
    inHeader = false;
    if (file) found.push([file, Number(hunk[1]), Number(hunk[2] ?? 1)]);
  }
  return found;
}

function untrackedHunks() {
  const names = git("ls-files", "--others", "--exclude-standard", "-z").split("\0");
  const sources = names.filter((name) => isSource(name) && isFile(name));
  return sources.map((name) => [name, 1, readFileSync(name, "utf8").replace(/\n$/, "").split("\n").length]);
}

function changedLines(base) {
  const changed = new Map();
  for (const [file, start, count] of [...diffHunks(base), ...untrackedHunks()]) {
    if (count) changed.set(file, [...(changed.get(file) ?? []), [start, start + count - 1]]);
  }
  return changed;
}

function strykerBin(folder) {
  const bin = join(folder, "node_modules/@stryker-mutator/core/bin/stryker.js");
  if (existsSync(bin)) return bin;
  if (dirname(folder) === folder) throw new Error("@stryker-mutator/core is not installed");
  return strykerBin(dirname(folder));
}

const ref = baseRef();
const base = git("merge-base", ref, "HEAD").trim();
rmSync(REPORT, { force: true });

const ranges = [];
for (const [file, hunks] of changedLines(base)) {
  if (!isSource(file)) continue;
  if (GLOB.test(file)) console.log(`NOT CHECKED (Stryker reads this name as a glob): ${file}`);
  else ranges.push(...hunks.map(([from, to]) => `${file}:${from}-${to}`));
}

if (ranges.length === 0) {
  console.log(`Nothing to mutate: no changed source lines since ${ref}.`);
  process.exit(0);
}

const run = spawnSync(
  process.execPath,
  [strykerBin(process.cwd()), "run", "--mutate", ranges.join(","), "--reporters", "clear-text,json"],
  { stdio: "inherit" },
);
process.exit(run.status ?? 1);
