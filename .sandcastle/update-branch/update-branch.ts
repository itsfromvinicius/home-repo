import * as fs from "node:fs";
import * as path from "node:path";
import { execFileSync } from "node:child_process";
import { type OwnerQuestion, ownerQuestion, ownerQuestionBlock } from "../agent-workflows/shared/owner-question.ts";

const factory = path.resolve(import.meta.dirname, "../..");
const PRODUCT_QUESTION = "**Pergunta de produto da atualização**";

function tree(action: string, input?: string): string {
  return execFileSync("python3", ["-P", "-m", "scripts.fabrica.atualiza_git", action], {
    encoding: "utf8",
    env: { ...process.env, CLAUDE_CODE_OAUTH_TOKEN: undefined, PYTHONPATH: factory },
    input,
    maxBuffer: 256 * 1024 * 1024,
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

async function resolveWithAgent(cwd: string, adjustable: string[]): Promise<string> {
  const { z } = await import("zod");
  const sandcastle = await import("@ai-hero/sandcastle");
  const { noSandbox } = await import("@ai-hero/sandcastle/sandboxes/no-sandbox");
  const { runWithExtraction } = await import("../agent-workflows/shared/run-with-extraction");
  const { claudeAgent, required } = await import("../agent-workflows/shared/common");
  const PR_NUMBER = required("PR_NUMBER");
  const result = await runWithExtraction({
    name: `update-branch-pr-${PR_NUMBER}`,
    cwd,
    agent: claudeAgent("analysis"),
    sandbox: noSandbox(),
    logging: { type: "stdout" },
    promptFile: path.join(import.meta.dirname, "prompt.md"),
    promptArgs: {
      PR_NUMBER,
      BRANCH: required("BRANCH"),
      BASE_REF: required("BASE_REF"),
      AJUSTAVEIS: adjustableList(adjustable),
    },
    output: sandcastle.Output.object({
      tag: "output",
      schema: z.object({
        comment: z.string().min(1),
        refusal: z.string().min(1).optional(),
        question: ownerQuestion.optional(),
      }),
    }),
    extractionPrompt: fs.readFileSync(path.join(import.meta.dirname, "extraction.md"), "utf8"),
  });
  if (result.output.refusal) {
    fail(result.output.refusal);
  }
  return withQuestion(result.output);
}

export function adjustableList(files: string[]): string {
  return files.map((file) => JSON.stringify(file)).join("\n") || "(none)";
}

export function withQuestion({ comment, question }: { comment: string; question?: OwnerQuestion }): string {
  if (!question) return comment;
  const options = question.opcoes.map(
    (option) => `- ${option}${option === question.recomendada ? " (recomendada)" : ""}`,
  );
  const asked = [question.pergunta, options.join("\n"), `Motivo: ${question.motivo}. Se errar: ${question.se_errar}`];
  return [PRODUCT_QUESTION, ...asked, ownerQuestionBlock(question), comment].join("\n\n");
}

export async function updateBranch(resolve = resolveWithAgent): Promise<void> {
  const state = tree("preparar");
  const plan = JSON.parse(state) as { pasta_do_agente: string; ajustaveis: string[] } | null;
  if (!plan) {
    return;
  }
  const comment = await resolve(plan.pasta_do_agente, plan.ajustaveis);
  write("comment.md", comment);
  if (comment.startsWith(PRODUCT_QUESTION)) {
    write("should_push.txt", "false");
    return;
  }
  tree("recolher", state);
}

if (import.meta.main) {
  await updateBranch();
}
