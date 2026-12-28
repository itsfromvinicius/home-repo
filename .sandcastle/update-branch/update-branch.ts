import * as fs from "node:fs";
import * as path from "node:path";
import { execFileSync } from "node:child_process";

function git(...args: string[]): string {
  return execFileSync("git", args, { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] }).trim();
}

function write(name: string, value: string): void {
  fs.writeFileSync(path.join(process.env.OUTPUT_DIR ?? "/tmp", name), value);
}

function fail(message: string): never {
  write("failure_reason.txt", message);
  throw new Error(message);
}

function tryMerge(baseSha: string): string[] {
  try {
    git("-c", "core.hooksPath=/dev/null", "merge", "--no-ff", baseSha, "--no-edit");
    return [];
  } catch {
    const conflicts = git("diff", "--name-only", "--diff-filter=U").split("\n").filter(Boolean);
    if (conflicts.length === 0) {
      fail("git merge failed but no conflicts reported — aborting.");
    }
    return conflicts;
  }
}

async function resolveWithAgent(): Promise<string> {
  const { z } = await import("zod");
  const sandcastle = await import("@ai-hero/sandcastle");
  const { noSandbox } = await import("@ai-hero/sandcastle/sandboxes/no-sandbox");
  const { runWithExtraction } = await import("../agent-workflows/shared/run-with-extraction");
  const { claudeAgent, required } = await import("../agent-workflows/shared/common");
  const PR_NUMBER = required("PR_NUMBER");
  const result = await runWithExtraction({
    name: `update-branch-pr-${PR_NUMBER}`,
    agent: claudeAgent("implementation"),
    sandbox: noSandbox(),
    logging: { type: "stdout" },
    promptFile: path.join(import.meta.dirname, "prompt.md"),
    promptArgs: { PR_NUMBER, BRANCH: required("BRANCH"), BASE_REF: required("BASE_REF") },
    output: sandcastle.Output.object({
      tag: "output",
      schema: z.object({ comment: z.string().min(1), refusal: z.string().min(1).optional() }),
    }),
    extractionPrompt: fs.readFileSync(path.join(import.meta.dirname, "extraction.md"), "utf8"),
  });
  if (result.output.refusal) {
    fail(result.output.refusal);
  }
  return result.output.comment;
}

function mergeInputs() {
  const { BASE_REF, BASE_SHA, BRANCH, HEAD_SHA } = process.env;
  if (!BASE_REF || !BASE_SHA || !BRANCH || !HEAD_SHA || git("rev-parse", "HEAD") !== HEAD_SHA) {
    fail("Branch advanced during update-branch run.");
  }
  return { BASE_REF, BASE_SHA, BRANCH, HEAD_SHA };
}

export async function updateBranch(resolve = resolveWithAgent): Promise<void> {
  const { BASE_REF, BASE_SHA, BRANCH, HEAD_SHA } = mergeInputs();
  if (git("merge-base", "HEAD", BASE_SHA) === BASE_SHA) {
    write(
      "comment.md",
      `\`agent:update-branch\`: branch is already up to date with \`origin/${BASE_REF}\`. No merge needed.`,
    );
    write("should_push.txt", "false");
    console.log("Already up to date — nothing to do.");
    return;
  }
  const conflicts = tryMerge(BASE_SHA);
  if (conflicts.length === 0) {
    write(
      "comment.md",
      `\`agent:update-branch\`: merged \`origin/${BASE_REF}\` (\`${BASE_SHA.slice(0, 7)}\`) into \`${BRANCH}\` cleanly — no conflicts.`,
    );
    write("should_push.txt", "true");
    console.log("Clean merge — wrapper will push.");
    return;
  }
  console.log(`Merge produced conflicts in ${conflicts.length} file(s) — invoking agent.`);
  if (process.env.FABRICA_ATUALIZA !== "tudo") {
    fail("Conflicts need the tudo mode.");
  }
  const comment = await resolve();
  const postSha = git("rev-parse", "HEAD");
  if (postSha === HEAD_SHA) {
    fail("Agent produced no commits — branch still at pre-merge HEAD.");
  }
  const unresolved = git("diff", "--name-only", "--diff-filter=U");
  if (unresolved) {
    fail(`Agent left unresolved conflicts in:\n${unresolved}`);
  }
  write("comment.md", comment);
  write("should_push.txt", "true");
  console.log(`Agent resolved conflicts. Wrapper will push ${postSha}.`);
}

if (import.meta.main) {
  const { medirEtapa } = await import("../agent-workflows/shared/common");
  medirEtapa("atualizacao");
  await updateBranch();
}
