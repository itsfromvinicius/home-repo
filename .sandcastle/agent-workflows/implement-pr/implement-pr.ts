import * as path from "node:path";
import * as sandcastle from "@ai-hero/sandcastle";
import { noSandbox } from "@ai-hero/sandcastle/sandboxes/no-sandbox";
import { claudeAgent, idleTimeoutSeconds, medirEtapa, required } from "../shared/common";

medirEtapa("retrabalho");

await sandcastle.run({
  name: "implement-pr",
  agent: claudeAgent("implementation"),
  idleTimeoutSeconds,
  sandbox: noSandbox(),
  logging: { type: "stdout" },
  promptFile: path.join(import.meta.dirname, "prompt.md"),
  promptArgs: {
    PR_NUMBER: required("PR_NUMBER"),
    BRANCH: required("BRANCH"),
    BASE_REF: required("BASE_REF"),
  },
});
