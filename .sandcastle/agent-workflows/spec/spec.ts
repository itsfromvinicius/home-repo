import * as path from "node:path";
import * as sandcastle from "@ai-hero/sandcastle";
import { noSandbox } from "@ai-hero/sandcastle/sandboxes/no-sandbox";
import { z } from "zod/v4";
import { codigo, cota } from "./falha";
import { claudeAgent, idleTimeoutSeconds, writeJson } from "../shared/common";
import { extractionPrompt } from "../shared/extraction-prompt";
import { runWithExtraction } from "../shared/run-with-extraction";

const line = z.string().regex(/^[^\r\n]+$/);
const citation = z.strictObject({ origem: line, trecho: line });
const schema = z.strictObject({
  problema: line,
  solucao: line,
  historias: z.array(line).min(1),
  decisoes: z.array(citation),
  testes: z.array(citation),
  perguntas: z.array(line),
});

const agent = claudeAgent("analysis");
const parse = agent.parseStreamLine.bind(agent);
let esgotou = false;
agent.parseStreamLine = (line) => {
  esgotou ||= cota(line);
  return parse(line);
};

try {
  const result = await runWithExtraction({
    name: "spec",
    agent,
    idleTimeoutSeconds,
    sandbox: noSandbox(),
    logging: { type: "stdout" },
    promptFile: path.join(import.meta.dirname, "prompt.md"),
    output: sandcastle.Output.object({ tag: "spec", schema }),
    extractionPrompt: extractionPrompt("spec", schema),
  });

  writeJson("spec.json", result.output);
} catch (erro) {
  process.exitCode = codigo(esgotou, erro);
}
