import { execFileSync } from "node:child_process";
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
const factory = process.env.FABRICA_BASE ?? "/var/lib/fabrica-base";
const cleanupMs = 2 * 60_000;
const leastResolutionMs = 3 * 60_000;
const abortGraceMs = 30_000;
const out = outputDir();
delete process.env.OUTPUT_DIR;
const options = {
  agent: {
    ...agent,
    parseStreamLine(line: string) {
      const events = agent.parseStreamLine(line);
      for (const event of events) {
        if (event.type === "result") final = event.result;
      }
      return events;
    },
  },
  idleTimeoutSeconds,
  sandbox: noSandbox(),
  logging: { type: "stdout" as const },
};
const produced = await sandcastle.run({
  ...options,
  name: "implement",
  promptArgs: { BASE_REF: required("BASE_REF"), SCRIPTS_NOTE: scriptsNote(), PRAZO: deadline },
  promptFile: path.join(import.meta.dirname, "prompt.md"),
});
const report = path.join(out, "relato.txt");
fs.rmSync(report, { force: true, recursive: true });
if (final) fs.writeFileSync(report, final, { flag: "wx", mode: 0o600 });

function junction(action: "abrir" | "fechar", input?: string) {
  const output = execFileSync("python3", ["-P", "-m", "scripts.fabrica.juntar", action], {
    encoding: "utf8",
    env: { ...process.env, CLAUDE_CODE_OAUTH_TOKEN: undefined, PYTHONPATH: factory },
    input,
    maxBuffer: 256 * 1024 * 1024,
    stdio: ["pipe", "pipe", "inherit"],
  });
  return JSON.parse(output);
}

function stoppedAfter(time: number) {
  const limit = `timeout -k 10s ${Math.floor(time / 1000)}s`;
  return {
    ...options.agent,
    buildPrintCommand(given: Parameters<typeof agent.buildPrintCommand>[0]) {
      const built = agent.buildPrintCommand(given);
      return { ...built, command: `${limit} ${built.command}` };
    },
  };
}

async function resolveConflict(files: string[], sessionId: string | undefined): Promise<void> {
  const time = killedAt.getTime() - Date.now() - cleanupMs;
  if (!sessionId || time < leastResolutionMs) return;
  await sandcastle.run({
    ...options,
    agent: stoppedAfter(time),
    name: "implement (conflict)",
    resumeSession: sessionId,
    signal: AbortSignal.timeout(time + abortGraceMs),
    prompt: [
      `The main branch moved. The workflow started merging it into your branch and git stopped on: ${files.join(", ")}.`,
      "Resolve every conflict keeping the intent of both sides; you know what you meant to do.",
      "Edit the files with the Edit tool, `git add` them and `git commit`. Do not abort or reset the merge.",
      "Then run again the tests of the files you touched, and commit any fix.",
      "Update in /tmp/pr-body.md every commit SHA that names your final commit.",
      "If the two sides require opposite product behaviour, or you cannot resolve safely, stop without committing.",
      `The session is still cut off at ${deadline}.`,
    ].join("\n"),
  });
}

async function joinMain(): Promise<string | null> {
  const plan = junction("abrir");
  if (!plan) return null;
  if (plan.motivo) return plan.motivo;
  try {
    await resolveConflict(plan.arquivos, produced.iterations.at(-1)?.sessionId);
  } catch (error) {
    console.warn(`::warning::The conflict resolution did not finish: ${error}`);
  }
  const missing = junction("fechar", JSON.stringify(plan));
  return missing && `${missing} (arquivos em conflito: ${plan.arquivos.join(", ")})`;
}

const note = path.join(out, "conflito.md");
fs.rmSync(note, { force: true, recursive: true });
try {
  const reason = await joinMain();
  if (reason) {
    fs.writeFileSync(
      note,
      `A PR abriu em conflito com a main: o implementador não concluiu a junção porque ${reason}. O commit dele está guardado e o \`agent:update-branch\` foi pedido.\n`,
      { flag: "wx" },
    );
  }
} catch (error) {
  console.warn(`::warning::Could not join main before the pull request: ${error}`);
}
