import * as fs from "node:fs";
import * as path from "node:path";
import { execFileSync } from "node:child_process";

const factory = path.resolve(import.meta.dirname, "../..");

function tree(action: string, input?: string): string {
  return execFileSync("python3", ["-P", "-m", "scripts.fabrica.atualiza_git", action], {
    encoding: "utf8",
    env: { ...process.env, PYTHONPATH: factory },
    input,
    stdio: ["pipe", "pipe", "inherit"],
  }).trim();
}

function write(name: string, value: string): void {
  fs.writeFileSync(path.join(process.env.OUTPUT_DIR ?? "/tmp", name), value);
}

function fail(message: string): never {
  write("failure_reason.txt", message);
  throw new Error(message);
}

async function resolveWithAgent(cwd: string): Promise<string> {
  const { z } = await import("zod");
  const sandcastle = await import("@ai-hero/sandcastle");
  const { noSandbox } = await import("@ai-hero/sandcastle/sandboxes/no-sandbox");
  const { runWithExtraction } = await import("../agent-workflows/shared/run-with-extraction");
  const { claudeAgent, required } = await import("../agent-workflows/shared/common");
  const PR_NUMBER = required("PR_NUMBER");
  const result = await runWithExtraction({
    name: `update-branch-pr-${PR_NUMBER}`,
    cwd,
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

export async function updateBranch(resolve = resolveWithAgent): Promise<void> {
  const state = tree("preparar");
  const plan = JSON.parse(state) as { mesa: string } | null;
  if (!plan) {
    return;
  }
  let comment: string;
  try {
    comment = await resolve(plan.mesa);
  } finally {
    tree("devolver", state);
  }
  write("comment.md", comment);
  tree("concluir", state);
}

if (import.meta.main) {
  await updateBranch();
}
