import * as fs from "node:fs";
import * as path from "node:path";
import { execSync, execFileSync } from "node:child_process";
import { z } from "zod";
import * as sandcastle from "@ai-hero/sandcastle";
import { noSandbox } from "@ai-hero/sandcastle/sandboxes/no-sandbox";
import { runWithExtraction } from "../agent-workflows/shared/run-with-extraction";
import { claudeAgent, outputDir, required } from "../agent-workflows/shared/common";

const PR_NUMBER = required("PR_NUMBER");
const BRANCH = required("BRANCH");
const BASE_REF = required("BASE_REF");
const OUTPUT_DIR = outputDir();

const preMergeSha = sh("git rev-parse HEAD").trim();
const baseSha = required("BASE_SHA");
if (preMergeSha !== required("HEAD_SHA")) {
  fail("Branch advanced during update-branch run.");
}
const mergeBase = execFileSync("git", ["merge-base", "HEAD", baseSha], { encoding: "utf8" }).trim();
if (mergeBase === baseSha) {
  writeComment(`\`agent:update-branch\`: branch is already up to date with \`origin/${BASE_REF}\`. No merge needed.`);
  writeNoPush();
  console.log("Already up to date — nothing to do.");
  process.exit(0);
}

const mergeResult = tryMerge();

if (mergeResult.status === "clean") {
  writeComment(
    `\`agent:update-branch\`: merged \`origin/${BASE_REF}\` (\`${baseSha.slice(0, 7)}\`) into \`${BRANCH}\` cleanly — no conflicts.`,
  );
  writePush();
  console.log("Clean merge — wrapper will push.");
  process.exit(0);
}

console.log(`Merge produced conflicts in ${mergeResult.conflicts.length} file(s) — invoking agent.`);

const PromptOutput = z.object({
  comment: z.string().min(1),
  refusal: z.string().min(1).optional(),
});

const result = await runWithExtraction({
  name: `update-branch-pr-${PR_NUMBER}`,
  agent: claudeAgent(),
  sandbox: noSandbox(),
  logging: { type: "stdout" },
  promptFile: path.join(import.meta.dirname, "prompt.md"),
  promptArgs: {
    PR_NUMBER,
    BRANCH,
    BASE_REF,
  },
  output: sandcastle.Output.object({
    tag: "output",
    schema: PromptOutput,
  }),
  extractionPrompt: fs.readFileSync(path.join(import.meta.dirname, "extraction.md"), "utf8"),
});

if (result.output.refusal) {
  fail(result.output.refusal);
}

const postSha = sh("git rev-parse HEAD").trim();
if (postSha === preMergeSha) {
  fail("Agent produced no commits — branch still at pre-merge HEAD.");
}

const unresolved = sh("git diff --name-only --diff-filter=U").trim();
if (unresolved) {
  fail(`Agent left unresolved conflicts in:\n${unresolved}`);
}

writeComment(result.output.comment);
writePush();
console.log(`Agent resolved conflicts. Wrapper will push ${postSha}.`);

function tryMerge(): { status: "clean" } | { status: "conflict"; conflicts: string[] } {
  try {
    execFileSync("git", ["-c", "core.hooksPath=/dev/null", "merge", "--no-ff", baseSha, "--no-edit"], {
      stdio: "inherit",
    });
    return { status: "clean" };
  } catch {
    const conflicts = sh("git diff --name-only --diff-filter=U")
      .split("\n")
      .map((l) => l.trim())
      .filter(Boolean);
    if (conflicts.length === 0) {
      fail("git merge failed but no conflicts reported — aborting.");
    }
    return { status: "conflict", conflicts };
  }
}

function writeComment(body: string): void {
  fs.writeFileSync(path.join(OUTPUT_DIR, "comment.md"), body);
}

function writePush(): void {
  fs.writeFileSync(path.join(OUTPUT_DIR, "should_push.txt"), "true");
}

function writeNoPush(): void {
  fs.writeFileSync(path.join(OUTPUT_DIR, "should_push.txt"), "false");
}

function sh(cmd: string): string {
  return execSync(cmd, { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] });
}

function fail(message: string): never {
  console.error(`\nFAILED: ${message}`);
  fs.writeFileSync(path.join(OUTPUT_DIR, "failure_reason.txt"), message);
  process.exit(1);
}
