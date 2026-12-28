import * as fs from "node:fs";
import * as path from "node:path";
import * as sandcastle from "@ai-hero/sandcastle";
import { observar } from "./medicao";

export { medirEtapa } from "./medicao";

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

const models = { implementation: "claude-sonnet-5-6", analysis: "claude-opus-5-6" } as const;

export const claudeAgent = (role: keyof typeof models) => {
  const effort = trial ? ("low" as const) : undefined;
  const agent = sandcastle.claudeCode(trial ? "claude-sonnet-4-6" : models[role], {
    ...(effort ? { effort } : {}),
    env: {
      CLAUDE_CODE_OAUTH_TOKEN: required("CLAUDE_CODE_OAUTH_TOKEN"),
      CLAUDE_CODE_SUBPROCESS_ENV_SCRUB: "1",
    },
  });
  return observar(agent, effort);
};
