import { readFileSync } from "node:fs";
import * as path from "node:path";
import * as sandcastle from "@ai-hero/sandcastle";
import { noSandbox } from "@ai-hero/sandcastle/sandboxes/no-sandbox";
import { claudeAgent, idleTimeoutSeconds, writeJson } from "../shared/common";
import { extractionPrompt } from "../shared/extraction-prompt";
import { runWithExtraction } from "../shared/run-with-extraction";
import { stageConfig } from "./stages";
import { signals } from "./tools";

const selecting = (process.env.ETAPA ?? "agent:explore") === "agent:explore";
const options = { agent: claudeAgent(selecting ? "selection" : "analysis") };
const agent = options.agent;
const number = process.env.EXPLORE_NUMBER;
if (number && process.send) {
  const parse = agent.parseStreamLine.bind(agent);
  agent.parseStreamLine = (line) => {
    for (const signal of signals(line)) process.send!(signal);
    return parse(line);
  };
}

const { schema, prompt, skills: guides } = stageConfig();
const skills = guides.map((file) =>
  readFileSync(path.join(import.meta.dirname, "../../../.agents/skills", file), "utf8"),
);
const result = await runWithExtraction({
  name: (process.env.ETAPA ?? "agent:explore").split(":")[1],
  agent,
  promptArgs: { NUMBER: number!, SKILLS: skills.join("\n\n") },
  idleTimeoutSeconds,
  sandbox: noSandbox(),
  logging: { type: "stdout" },
  promptFile: path.join(import.meta.dirname, "..", prompt),
  output: sandcastle.Output.object({ tag: "plan", schema }),
  extractionPrompt: extractionPrompt("plan", schema),
});

if (process.send) process.send({ plan: result.output });
else writeJson("plan.json", result.output);
