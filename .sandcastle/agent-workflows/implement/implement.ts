import * as fs from "node:fs";
import * as path from "node:path";
import * as sandcastle from "@ai-hero/sandcastle";
import { noSandbox } from "@ai-hero/sandcastle/sandboxes/no-sandbox";
import { claudeAgent, idleTimeoutSeconds, outputDir, required, scriptsNote } from "../shared/common";

const minutesBeforeKill = 38;
const killedAt = new Date(Date.now() + minutesBeforeKill * 60_000);
const deadline = `${killedAt.toISOString().slice(0, 16).replace("T", " ")} UTC`;

const agent = claudeAgent("implementation");
let final = "";
const out = outputDir();
delete process.env.OUTPUT_DIR;
await sandcastle.run({
  name: "implement",
  promptArgs: { BASE_REF: required("BASE_REF"), SCRIPTS_NOTE: scriptsNote(), PRAZO: deadline },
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
const report = path.join(out, "relato.txt");
fs.rmSync(report, { force: true, recursive: true });
if (final) fs.writeFileSync(report, final, { flag: "wx", mode: 0o600 });
