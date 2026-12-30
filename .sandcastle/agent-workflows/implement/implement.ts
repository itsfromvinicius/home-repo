import * as fs from "node:fs";
import * as path from "node:path";
import * as sandcastle from "@ai-hero/sandcastle";
import { noSandbox } from "@ai-hero/sandcastle/sandboxes/no-sandbox";
import { claudeAgent, idleTimeoutSeconds, outputDir, required } from "../shared/common";

const list = path.join(import.meta.dirname, "../../../scripts/fabrica/pastas_vedadas.json");
const forbidden: string[] = JSON.parse(fs.readFileSync(list, "utf8"));

const agent = claudeAgent("implementation");
let final = "";
await sandcastle.run({
  name: "implement",
  promptArgs: { BASE_REF: required("BASE_REF"), VEDADAS: forbidden.map((dir) => `\`${dir}\``).join(", ") },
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
  logging: { type: "file", path: path.join(outputDir(), "implement.log") },
  promptFile: path.join(import.meta.dirname, "prompt.md"),
});
if (final) fs.writeFileSync(path.join(outputDir(), "relato.txt"), final, { flag: "wx", mode: 0o600 });
