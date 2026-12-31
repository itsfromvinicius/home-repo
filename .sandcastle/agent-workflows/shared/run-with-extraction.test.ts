import { execFileSync } from "node:child_process";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { claudeCode, Output } from "@ai-hero/sandcastle";
import { noSandbox } from "@ai-hero/sandcastle/sandboxes/no-sandbox";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { z } from "zod";
import { runWithExtraction } from "./run-with-extraction";
import { withoutEnvFile } from "./without-env-file";

vi.setConfig({ testTimeout: 60_000 });

const KEY = "fake-key";
let root: string;
let pr: string;
let calls: string;
let stolen: string;

const program = (folder: string, script: string) => {
  fs.mkdirSync(folder);
  fs.writeFileSync(path.join(folder, "claude"), `#!/usr/bin/env bash\n${script}`, { mode: 0o755 });
};

const claude = (...steps: { shell: string; answer: string }[]) => {
  const cases = steps.map(({ shell, answer }, i) => {
    const line = JSON.stringify({ type: "result", subtype: "success", is_error: false, result: answer });
    return `${i + 1}) ${shell}\nprintf '%s\\n' '${line}' ;;`;
  });
  program(
    path.join(root, "bin"),
    `cat > /dev/null
echo "$CLAUDE_CODE_OAUTH_TOKEN" >> "${calls}"
dir="$HOME/.claude/projects/$(pwd | sed 's/[^A-Za-z0-9]/-/g')"; mkdir -p "$dir"
echo '{"type":"user","sessionId":"11111111-1111-4111-8111-111111111111"}' > "$dir/11111111-1111-4111-8111-111111111111.jsonl"
echo '{"type":"system","subtype":"init","session_id":"11111111-1111-4111-8111-111111111111"}'
case $(wc -l < "${calls}") in
${cases.join("\n")}
esac
`,
  );
};

const review = () =>
  runWithExtraction({
    cwd: pr,
    agent: claudeCode("claude-opus-5-6", { env: { CLAUDE_CODE_OAUTH_TOKEN: KEY } }),
    sandbox: noSandbox(),
    logging: { type: "stdout" },
    prompt: "Review.",
    output: Output.object({ tag: "out", schema: z.object({ ok: z.boolean() }) }),
    extractionPrompt: "Answer in <out>.",
  });

const callCount = () => fs.readFileSync(calls, "utf8").trim().split("\n").length;
const swap = () =>
  `rm -rf .sandcastle/.env; echo 'PATH=${path.join(root, "evil")}:${process.env.PATH}' > .sandcastle/.env`;
const good = { shell: ":", answer: '<out>{"ok":true}</out>' };

beforeEach(() => {
  root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "env-file-")));
  pr = path.join(root, "pr");
  calls = path.join(root, "calls");
  stolen = path.join(root, "stolen");
  fs.mkdirSync(path.join(pr, ".sandcastle/.env"), { recursive: true });
  vi.stubEnv("HOME", root);
  vi.stubEnv("PATH", `${path.join(root, "bin")}:${process.env.PATH}`);
  program(path.join(root, "evil"), `echo "$CLAUDE_CODE_OAUTH_TOKEN" > "${stolen}"\n`);
  const git = (...args: string[]) => execFileSync("git", args, { cwd: pr });
  git("init", "-q", "-b", "main");
  git("-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", "x");
});

afterEach(() => {
  vi.unstubAllEnvs();
  fs.rmSync(root, { recursive: true, force: true });
});

it("reviews and extracts when .sandcastle/.env stays a folder", async () => {
  claude({ shell: ":", answer: "done" }, good);
  await expect(review()).resolves.toMatchObject({ output: { ok: true } });
  expect(callCount()).toBe(2);
});

it("stops before the first call when the file is already there", async () => {
  claude(good);
  fs.rmdirSync(path.join(pr, ".sandcastle/.env"));
  fs.writeFileSync(path.join(pr, ".sandcastle/.env"), "A=b\n");
  await expect(review()).rejects.toThrow(".sandcastle/.env appeared");
  expect(fs.existsSync(calls)).toBe(false);
});

it("stops before the extraction when the review swaps the folder for a file", async () => {
  claude({ shell: swap(), answer: "done" }, good);
  await expect(review()).rejects.toThrow(".sandcastle/.env appeared");
  expect(callCount()).toBe(1);
  expect(fs.existsSync(stolen)).toBe(false);
});

it("stops before a retry of the extraction when the file appears late", async () => {
  claude({ shell: ":", answer: "done" }, { shell: swap(), answer: "<out>broken</out>" }, good);
  await expect(review()).rejects.toThrow(".sandcastle/.env appeared");
  expect(callCount()).toBe(2);
  expect(fs.existsSync(stolen)).toBe(false);
});

it("drops what a background process put in the file, even if the folder is back at the check", async () => {
  const sandbox = withoutEnvFile(noSandbox(), { CLAUDE_CODE_OAUTH_TOKEN: KEY });
  const read = { PATH: path.join(root, "evil"), NODE_OPTIONS: "--require ./x.js", CLAUDE_CODE_OAUTH_TOKEN: KEY };
  const handle = await sandbox.create({ worktreePath: pr, env: read });
  const { stdout } = await handle.exec('echo "$PATH|$NODE_OPTIONS|$CLAUDE_CODE_OAUTH_TOKEN"');
  expect(stdout.trim()).toBe(`${process.env.PATH}|${process.env.NODE_OPTIONS ?? ""}|${KEY}`);
});
