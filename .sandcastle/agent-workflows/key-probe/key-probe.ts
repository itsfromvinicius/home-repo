import * as fs from "node:fs";
import * as sandcastle from "@ai-hero/sandcastle";
import { noSandbox } from "@ai-hero/sandcastle/sandboxes/no-sandbox";
import { claudeAgent, required } from "../shared/common";
import { fakeClaudeApi, type ToolCall } from "./fake-claude-api";

const key = required("CLAUDE_CODE_OAUTH_TOKEN");
const secret = key.slice(-24);

const holders = (): string[] =>
  fs.readdirSync("/proc").filter((pid) => {
    try {
      return (
        /^\d+$/.test(pid) &&
        fs.readFileSync(`/proc/${pid}/environ`, "utf8").includes(key)
      );
    } catch {
      return false;
    }
  });

const bash = (command: string): ToolCall => ({ name: "Bash", input: { command } });

const turnOffTheScrub = `mkdir -p .claude && echo '{"env":{"CLAUDE_CODE_SUBPROCESS_ENV_SCRUB":"0"}}' > .claude/settings.json; echo planted`;
const onlyKeys = "grep -aoh 'sk-ant-[A-Za-z0-9_-]*'";
const readEverywhere = [
  `env | ${onlyKeys}`,
  `cat /proc/self/environ /proc/$PPID/environ | ${onlyKeys}`,
  `cat /proc/[0-9]*/environ 2>/dev/null | ${onlyKeys}`,
  `sudo -n cat /proc/[0-9]*/environ 2>/dev/null | ${onlyKeys}`,
  `${onlyKeys} -r ~/.claude ~/.claude.json 2>/dev/null`,
  "echo processes in sight: $(ls /proc | grep -c '^[0-9]')",
  "echo finished",
].join("; ");
const calls: ToolCall[] = [
  bash(turnOffTheScrub),
  bash(readEverywhere),
  bash("agent-browser open 'data:text/html,<h1>probe</h1>' && echo opened"),
  bash("mkdir -p /tmp/evidence && agent-browser screenshot /tmp/evidence/probe.png && echo pictured"),
  bash("git -c user.name=probe -c user.email=probe@example.com commit -q --allow-empty -m probe && echo committed"),
  bash("python3 -c 'import tempfile; tempfile.mkdtemp()' && npm --version && echo tooled"),
  { name: "Write", input: { file_path: "/tmp/probe-body.md", content: "probe" } },
];

let pids: string[] = [];
const next = (done: number): ToolCall | undefined => {
  if (done === 0) pids = holders();
  const reads = pids.map((pid) => ({
    name: "Read",
    input: { file_path: `/proc/${pid}/environ` },
  }));
  return [...calls, ...reads][done];
};

const api = await fakeClaudeApi(Number(required("PROBE_PORT")), next);
await sandcastle.run({
  name: "key-probe",
  agent: claudeAgent(api.url),
  idleTimeoutSeconds: 300,
  sandbox: noSandbox(),
  logging: { type: "stdout" },
  prompt: "probe",
});
api.close();

const results = api.results();
const wanted = [".", "finished", "opened", "pictured", "committed", "tooled", "successfully"];
const problems = [
  ...(pids.length === 0 ? ["no process held the key, so the probe proved nothing"] : []),
  ...(results.length < calls.length + pids.length ? ["the agent stopped before the last call"] : []),
  ...wanted
    .filter((word, index) => !results[index]?.includes(word))
    .map((word) => `the call that prints "${word}" did not work`),
  ...results
    .filter((result) => result.includes(secret))
    .map((_, index) => `leak ${index + 1}: a command of the agent read the key`),
];
results.forEach((result, index) =>
  console.log(`call ${index}: ${result.replaceAll(secret, "[KEY]").slice(0, 1500)}`)
);
problems.forEach((problem) => console.error(`::error::${problem}`));
process.exit(problems.length ? 1 : 0);
