import * as fs from "node:fs";
import * as path from "node:path";
import * as sandcastle from "@ai-hero/sandcastle";
import { noSandbox } from "@ai-hero/sandcastle/sandboxes/no-sandbox";
import { claudeAgent, forbiddenFolders, idleTimeoutSeconds, outputDir, required, scriptsNote } from "../shared/common";

const agent = claudeAgent("implementation");
let final = "";
await sandcastle.run({
  name: "implement",
  promptArgs: { BASE_REF: required("BASE_REF"), VEDADAS: forbiddenFolders(), SCRIPTS_NOTE: scriptsNote() },
  agent: {
    ...agent,
    parseStreamLine(line) {
      const events = agent.parseStreamLine(line);
      for (const event of events) {
        if (event.type === "result") final = event.result;
      }
      return events;
    },
  },
  idleTimeoutSeconds,
  sandbox: noSandbox(),
  logging: { type: "stdout" },
  promptFile: path.join(import.meta.dirname, "prompt.md"),
});
if (final) fs.writeFileSync(path.join(outputDir(), "relato.txt"), final, { flag: "wx", mode: 0o600 });
