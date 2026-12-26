import * as path from "node:path";
import * as sandcastle from "@ai-hero/sandcastle";
import { noSandbox } from "@ai-hero/sandcastle/sandboxes/no-sandbox";
import { claudeAgent, idleTimeoutSeconds, required } from "../shared/common";

await sandcastle.run({
  name: "conserto",
  agent: claudeAgent(process.env.VEZ === "3" ? "review" : "implement"),
  cwd: required("PASTA_DA_PR"),
  idleTimeoutSeconds,
  sandbox: noSandbox(),
  logging: { type: "stdout" },
  promptFile: path.join(import.meta.dirname, "prompt.md"),
});
