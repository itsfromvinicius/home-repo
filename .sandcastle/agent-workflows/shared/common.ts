import * as fs from "node:fs";
import * as path from "node:path";
import * as sandcastle from "@ai-hero/sandcastle";
import { measured } from "./measurement";

export const idleTimeoutSeconds = 30 * 60;

export const outputDir = (): string => process.env.OUTPUT_DIR ?? "/tmp";

export const required = (name: string): string => {
  const value = process.env[name];
  if (!value) {
    console.error(`Missing required env var: ${name}`);
    process.exit(1);
  }
  return value;
};

export const writeJson = (filename: string, value: unknown): void => {
  fs.mkdirSync(outputDir(), { recursive: true });
  fs.writeFileSync(path.join(outputDir(), filename), JSON.stringify(value, null, 2));
};

const trial = process.env.GITHUB_REPOSITORY === "itsfromvinicius/fabrica-teste";

const models = {
  implementation: "claude-sonnet-5-6",
  analysis: "claude-opus-5-6",
  selection: "claude-sonnet-5-6",
} as const;

export const claudeAgent = (role: keyof typeof models) =>
  measured(
    sandcastle.claudeCode(trial ? "claude-sonnet-4-6" : models[role], {
      ...(trial || role === "selection" ? { effort: "low" as const } : {}),
      env: {
        CLAUDE_CODE_OAUTH_TOKEN: required("CLAUDE_CODE_OAUTH_TOKEN"),
        CLAUDE_CODE_SUBPROCESS_ENV_SCRUB: "1",
      },
    }),
  );

const closedWorkflows = (): string =>
  (process.env.FLUXOS_ABERTOS === "sim"
    ? [
        "Change `.github/workflows/` and `.github/actions/` only if the request needs it: a",
        "workflow that can write from a branch makes the whole delivery wait for the owner's",
        "yes. When `scripts/` or `.sandcastle/` can solve it, prefer them.",
      ]
    : [
        "Leave `.github/workflows/` and `.github/actions/` untouched: they are still closed",
        "to the factory, and the whole delivery is refused when a commit changes them.",
      ]
  ).join("\n");

export const scriptsNote = (): string =>
  [
    'In this job the shell cannot write under `scripts/` ("Read-only file system").',
    "That is expected, and never a reason to give up or to refuse: create and change",
    "those files with the Edit and Write tools, and commit as usual. A formatter or",
    "`git checkout` cannot write there either, so apply the change with Edit. To",
    "delete or rename a file there, use `git rm --cached` on the old path, without",
    "editing the old file first; the leftover copy is expected and the workflow",
    "removes it. It is no way around a rule: whatever the tool, leave anything this",
    "prompt forbids untouched.",
    closedWorkflows(),
  ]
    .filter(Boolean)
    .join("\n");
