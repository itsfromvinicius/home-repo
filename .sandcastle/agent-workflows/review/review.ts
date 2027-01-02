import { execFileSync } from "node:child_process";
import * as fs from "node:fs";
import * as path from "node:path";
import * as sandcastle from "@ai-hero/sandcastle";
import { noSandbox } from "@ai-hero/sandcastle/sandboxes/no-sandbox";
import type { z } from "zod/v4";
import { claudeAgent, idleTimeoutSeconds, required, writeJson, scriptsNote } from "../shared/common";
import { extractionPrompt } from "../shared/extraction-prompt";
import { runWithExtraction } from "../shared/run-with-extraction";
import { diffLines } from "./diff-lines";
import { addLeftFindings, addOwnerDecision } from "./left-findings";
import { reviewSchema } from "./review-schema";

const BASE_REF = required("BASE_REF");
const VERDICT = "/tmp/review-verdict.md";

const SEALED = "/var/lib/fabrica-base";

const options = {
  name: "review",
  agent: claudeAgent("analysis"),
  idleTimeoutSeconds,
  sandbox: noSandbox(),
  logging: { type: "stdout" as const },
  output: sandcastle.Output.object({ tag: "comments", schema: reviewSchema }),
  extractionPrompt: extractionPrompt("comments", reviewSchema),
};

const result = await runWithExtraction({
  ...options,
  promptFile: path.join(import.meta.dirname, "prompt.md"),
  promptArgs: {
    PR_NUMBER: required("PR_NUMBER"),
    BRANCH: required("BRANCH"),
    BASE_REF,
    SCRIPTS_NOTE: scriptsNote(),
  },
});

type Works = { incomplete: string | null; section: string };

const checkWorks = (review: z.infer<typeof reviewSchema>): Works => {
  const root = fs.existsSync(SEALED) ? SEALED : path.resolve(import.meta.dirname, "../../..");
  const said = execFileSync("python3", ["-P", "-m", "scripts.fabrica.funciona", BASE_REF], {
    encoding: "utf8",
    input: JSON.stringify(review),
    env: { ...process.env, PYTHONPATH: root },
  });
  return JSON.parse(said) as Works;
};

const completeWorks = async () => {
  const review = result.output;
  const first = checkWorks(review);
  if (!first.incomplete) return { review, works: first };
  const again = await runWithExtraction({
    ...options,
    resumeSession: result.iterations.at(-1)?.sessionId,
    prompt: [
      `A script refused your Funciona answer: ${first.incomplete}.`,
      "This is the same review and the only return. Complete it: use the change, fix what is broken",
      "and update /tmp/review-verdict.md. Your final answer covers the whole review.",
    ].join("\n"),
  });
  return { review: again.output, works: checkWorks(again.output) };
};

const { review, works } = await completeWorks();

const git = (...args: string[]): string => execFileSync("git", args, { encoding: "utf8", maxBuffer: 64 * 1024 * 1024 });

const hunks = diffLines(git("diff", `refs/remotes/origin/${BASE_REF}...HEAD`));
const { comments: found, ...results }: z.infer<typeof reviewSchema> = review;
Object.assign(results.works, { incomplete: works.incomplete ?? "" });
const inDiff = ({ path: file, line }: { path: string; line: number }) => hunks.get(file)?.has(line) ?? false;
const posted = found.filter(inDiff);
const dropped = found.filter((comment) => !inDiff(comment));
for (const { path: file, line } of dropped) {
  console.error(`${file}:${line} is not in the diff: the finding goes in the verdict.`);
}

const verdict = fs.existsSync(VERDICT)
  ? fs.readFileSync(VERDICT, "utf8")
  : "The review run produced no verdict. See the logs. Re-add `agent:review` to retry.\n";
const answered = `${verdict.trimEnd()}\n\n${works.section}\n`;
fs.writeFileSync(VERDICT, addOwnerDecision(addLeftFindings(answered, posted, dropped), results.ownerDecision));

writeJson("review-findings.json", { ...results, findings: found });

writeJson("review-comments.json", {
  commit_id: git("rev-parse", "HEAD").trim(),
  event: "COMMENT",
  body: "The findings this review left for you, on their lines. The verdict is in its own comment.",
  comments: posted.map(({ path: file, line, body }) => ({
    path: file,
    line,
    body,
    side: "RIGHT",
  })),
});
