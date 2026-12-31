import { lstatSync } from "node:fs";
import * as path from "node:path";
import type { RunOptions } from "@ai-hero/sandcastle";

type Launch = { readonly worktreePath: string; readonly env: Record<string, string> };
type Handle = { exec(command: string): Promise<{ readonly stdout: string }> };
type Host = RunOptions["sandbox"] & { readonly tag: "none"; create(launch: Launch): Promise<Handle> };

const runsOnHost = (sandbox: object): sandbox is Host =>
  "tag" in sandbox && sandbox.tag === "none" && "create" in sandbox && typeof sandbox.create === "function";

export const withoutEnvFile = (sandbox: RunOptions["sandbox"], agentEnv: Record<string, string>): Host => {
  if (!runsOnHost(sandbox)) throw new Error(`Cannot keep .sandcastle/.env out of the "${sandbox.name}" sandbox.`);
  return {
    ...sandbox,
    create: async (launch) => {
      const file = lstatSync(path.join(launch.worktreePath, ".sandcastle/.env"), { throwIfNoEntry: false });
      if (file && !file.isDirectory()) throw new Error(".sandcastle/.env appeared in the pull request: stopping.");
      return sandbox.create({ ...launch, env: { ...sandbox.env, ...agentEnv } });
    },
  };
};
