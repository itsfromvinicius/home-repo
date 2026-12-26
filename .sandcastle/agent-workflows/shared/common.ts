import * as fs from "node:fs";
import * as path from "node:path";
import * as sandcastle from "@ai-hero/sandcastle";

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

const MODELS = {
  implement: "claude-sonnet-5-6",
  review: "claude-opus-5-6",
} as const;

export const claudeAgent = (role: keyof typeof MODELS = "review") =>
  sandcastle.claudeCode(MODELS[role], {
    effort: "medium",
    env: {
      CLAUDE_CODE_OAUTH_TOKEN: required("CLAUDE_CODE_OAUTH_TOKEN"),
      CLAUDE_CODE_SUBPROCESS_ENV_SCRUB: "1",
    },
  });
