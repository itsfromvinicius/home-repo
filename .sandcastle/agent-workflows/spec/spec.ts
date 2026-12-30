import { prompt } from "./prompt";
import * as sandcastle from "@ai-hero/sandcastle";
import { noSandbox } from "@ai-hero/sandcastle/sandboxes/no-sandbox";
import { z } from "zod/v4";
import { codigo, cota } from "./falha";
import { claudeAgent, idleTimeoutSeconds, writeJson } from "../shared/common";
import { extractionPrompt } from "../shared/extraction-prompt";
import { runWithExtraction } from "../shared/run-with-extraction";

const text = z.string().trim().min(1);
const line = text.regex(/^[^\r\n]+$/);
const citation = z.strictObject({ origem: line, trecho: text, sintese: text });
const decisions = z.array(z.union([citation, z.strictObject({ proposta: text })])).min(1);
const schema = z.strictObject({
  problema: text,
  solucao: text,
  historias: z.array(line.regex(/^Como .+ quero .+ para .+$/)).min(1),
  decisoes: decisions,
  testes: decisions,
  costuras: decisions,
  fora_do_escopo: text,
  notas: text,
  perguntas_dono: z.array(text),
  perguntas_chief: z.array(text),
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
    prompt: prompt(),
    output: sandcastle.Output.object({ tag: "spec", schema }),
    extractionPrompt: extractionPrompt("spec", schema),
  });

  writeJson("spec.json", result.output);
} catch (erro) {
  process.exitCode = codigo(esgotou, erro);
}
