import * as fs from "node:fs";
import * as path from "node:path";
import * as sandcastle from "@ai-hero/sandcastle";
import { noSandbox } from "@ai-hero/sandcastle/sandboxes/no-sandbox";
import { claudeAgent, idleTimeoutSeconds, required } from "../shared/common";

const list = path.join(import.meta.dirname, "../../../scripts/fabrica/pastas_vedadas.json");
const forbidden: string[] = JSON.parse(fs.readFileSync(list, "utf8"));

await sandcastle.run({
  name: "implement",
  promptArgs: { BASE_REF: required("BASE_REF"), VEDADAS: forbidden.map((dir) => `\`${dir}\``).join(", ") },
  agent: claudeAgent("implementation"),
  idleTimeoutSeconds,
  sandbox: noSandbox(),
  logging: { type: "stdout" },
  promptFile: path.join(import.meta.dirname, "prompt.md"),
});
