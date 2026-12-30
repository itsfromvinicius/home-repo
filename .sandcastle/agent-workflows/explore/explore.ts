import * as path from "node:path";
import * as sandcastle from "@ai-hero/sandcastle";
import { noSandbox } from "@ai-hero/sandcastle/sandboxes/no-sandbox";
import { claudeAgent, idleTimeoutSeconds, writeJson } from "../shared/common";
import { extractionPrompt } from "../shared/extraction-prompt";
import { runWithExtraction } from "../shared/run-with-extraction";
import { explorePlanSchema } from "./plan-schema";
import { signals } from "./tools";

const options = { agent: claudeAgent("analysis") };
const agent = options.agent;
const number = process.env.EXPLORE_NUMBER;
if (number && process.send) {
  const parse = agent.parseStreamLine.bind(agent);
  agent.parseStreamLine = (line) => {
    for (const signal of signals(line)) process.send!(signal);
    return parse(line);
  };
}

const result = await runWithExtraction({
  name: "explore",
  agent,
  promptArgs: { NUMBER: number! },
  idleTimeoutSeconds,
  sandbox: noSandbox(),
  logging: { type: "stdout" },
  promptFile: path.join(import.meta.dirname, "prompt.md"),
  output: sandcastle.Output.object({ tag: "plan", schema: explorePlanSchema }),
  extractionPrompt: extractionPrompt("plan", explorePlanSchema),
});

if (process.send) process.send({ plan: result.output });
else writeJson("plan.json", result.output);
