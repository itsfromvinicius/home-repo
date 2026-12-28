import * as path from "node:path";
import * as sandcastle from "@ai-hero/sandcastle";
import { noSandbox } from "@ai-hero/sandcastle/sandboxes/no-sandbox";
import { claudeAgent, idleTimeoutSeconds, medirEtapa, required } from "../shared/common";

medirEtapa("implementacao");

await sandcastle.run({
  name: "implement",
  promptArgs: { BASE_REF: required("BASE_REF") },
  agent: claudeAgent("implementation"),
  idleTimeoutSeconds,
  sandbox: noSandbox(),
  logging: { type: "stdout" },
  promptFile: path.join(import.meta.dirname, "prompt.md"),
});
