import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { chmodSync, cpSync, mkdirSync, mkdtempSync, readFileSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test, type TestContext } from "node:test";
import { adjustableList, updateBranch, withQuestion } from "./update-branch.ts";

function git(...args: string[]) {
  return execFileSync("git", args, { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] }).trim();
}

function setup(t: TestContext, file: string) {
  const previous = process.cwd();
  const env = { ...process.env };
  const temp = mkdtempSync(join(tmpdir(), "update-branch-"));
  const repo = join(temp, "pr");
  const out = join(temp, "out");
  mkdirSync(repo);
  mkdirSync(out);
  t.after(() => {
    process.env = env;
    process.chdir(previous);
    execFileSync("chmod", ["-R", "u+w", temp]);
    rmSync(temp, { recursive: true, force: true });
  });
  process.chdir(repo);
  git("init", "-qb", "main");
  git("config", "user.name", "Test");
  git("config", "user.email", "test@example.org");
  git("commit", "-qm", "Initial", "--allow-empty");
  git("checkout", "-qb", "work");
  writeFileSync("work.txt", "work\n");
  git("add", ".");
  git("commit", "-qm", "PR work");
  const head = git("rev-parse", "HEAD");
  git("checkout", "-q", "main");
  writeFileSync(file, "main\n");
  git("add", ".");
  git("commit", "-qm", "Main moved");
  const base = git("rev-parse", "HEAD");
  git("checkout", "-q", "work");
  Object.assign(process.env, {
    HEAD_SHA: head,
    BASE_SHA: base,
    BASE_REF: "main",
    BRANCH: "work",
    OUTPUT_DIR: out,
    RUNNER_TEMP: temp,
    FABRICA_ATUALIZA: "tudo",
  });
  const output = (name: string) => readFileSync(join(out, name), "utf8");
  return { head, base, repo, output };
}

test("clean merge keeps exact parents without starting the agent", async (t) => {
  const { head, base, output } = setup(t, "main.txt");
  await updateBranch(() => assert.fail("clean merge must not start an agent"));
  assert.equal(git("show", "-s", "--format=%P", "HEAD"), `${head} ${base}`);
  assert.equal(output("should_push.txt"), "true");
  assert.match(output("comment.md"), /no conflicts/);
});

test("up to date cannot push", async (t) => {
  const { head, output } = setup(t, "main.txt");
  process.env.BASE_SHA = head;
  await updateBranch(() => assert.fail("up to date must not start an agent"));
  assert.equal(git("rev-parse", "HEAD"), head);
  assert.equal(output("should_push.txt"), "false");
});

test("real conflict is never sent to the agent in limpas mode", async (t) => {
  const { output } = setup(t, "work.txt");
  process.env.FABRICA_ATUALIZA = "limpas";
  await updateBranch(() => assert.fail("limpas must not start an agent"));
  assert.equal(output("should_push.txt"), "false");
  assert.match(output("comment.md"), /modo tudo/);
});

function join_in_clean_job(repo: string) {
  const temp = join(repo, "..");
  const clean = join(temp, "clean");
  renameSync(join(temp, "out"), join(temp, "resolucao"));
  cpSync(join(temp, "copy"), clean, { recursive: true });
  execFileSync("python3", ["-P", "-m", "scripts.fabrica.atualiza_git", "juntar"], {
    cwd: clean,
    env: { ...process.env, PYTHONPATH: join(import.meta.dirname, "../.."), RESOLUCAO: join(temp, "resolucao") },
  });
  process.chdir(clean);
}

test("the agent only edits and the clean job commits the merge", async (t) => {
  const { base, head, repo, output } = setup(t, "work.txt");
  cpSync(repo, join(repo, "../copy"), { recursive: true });
  await updateBranch(async (folder, adjustable) => {
    assert.deepEqual(adjustable, []);
    writeFileSync(join(folder, "pr", "work.txt"), "work\nmain\n");
    return "Both changes were kept.";
  });
  join_in_clean_job(repo);
  assert.equal(git("show", "-s", "--format=%P", "HEAD"), `${head} ${base}`);
  assert.equal(git("show", "HEAD:work.txt"), "work\nmain");
  assert.equal(output("comment.md"), "Both changes were kept.");
  assert.equal(output("should_push.txt"), "true");
});

test("the agent receives one adjustable file per line, quoted", () => {
  assert.equal(adjustableList(["a.py", "b\nc.py"]), '"a.py"\n"b\\nc.py"');
  assert.equal(adjustableList([]), "(none)");
});

test("a product question pushes nothing and reaches the publisher", async (t) => {
  const { output } = setup(t, "work.txt");
  await updateBranch(async () =>
    withQuestion({
      comment: "Nothing resolved.",
      question: { pergunta: "Keep A or B?", opcoes: ["A", "B"], recomendada: "A", motivo: "safer", se_errar: "revert" },
    }),
  );
  assert.equal(output("should_push.txt"), "false");
  assert.match(output("comment.md"), /^\*\*Pergunta de produto da atualização\*\*\n\nKeep A or B\?/);
  assert.match(output("comment.md"), /\n\n- A \(recomendada\)\n- B\n\nMotivo: safer\. Se errar: revert\n\n<!--/);
  assert.match(output("comment.md"), /-->\n\nNothing resolved\.$/);
  assert.equal(withQuestion({ comment: "Both kept." }), "Both kept.");
  assert.match(output("comment.md"), /<!-- fabrica:decisao\n\{"pergunta":"Keep A or B\?"/);
});

test("a list both sides only grew is joined without the agent", async (t) => {
  const { head, base, output } = setup(t, "main.txt");
  git("checkout", "-q", "main");
  writeFileSync("list.md", "- one\n");
  git("add", ".");
  git("commit", "-qm", "List");
  const start = git("rev-parse", "HEAD");
  git("checkout", "-q", "work");
  git("merge", "-q", "--no-edit", start);
  writeFileSync("list.md", "- one\n- pr\n");
  git("commit", "-qam", "PR item");
  process.env.HEAD_SHA = git("rev-parse", "HEAD");
  git("checkout", "-q", "main");
  writeFileSync("list.md", "- one\n- main\n");
  git("commit", "-qam", "Main item");
  process.env.BASE_SHA = git("rev-parse", "HEAD");
  git("checkout", "-q", "work");
  assert.notEqual(process.env.HEAD_SHA, head);
  assert.notEqual(process.env.BASE_SHA, base);
  await updateBranch(() => assert.fail("a list must not start an agent"));
  assert.equal(git("show", "HEAD:list.md"), "- one\n- main\n- pr");
  assert.equal(output("should_push.txt"), "true");
  assert.match(output("comment.md"), /por script/);
});

test("a change outside the conflict is refused", async (t) => {
  const { output } = setup(t, "work.txt");
  await updateBranch(async (folder) => {
    const pr = join(folder, "pr");
    writeFileSync(join(pr, "work.txt"), "work\nmain\n");
    chmodSync(pr, 0o755);
    writeFileSync(join(pr, "extra.txt"), "extra\n");
    return "Done.";
  });
  assert.equal(output("should_push.txt"), "false");
  assert.match(output("comment.md"), /fora do conflito.*extra\.txt/);
});

test("the trusted Python never receives the Claude key", async (t) => {
  const { repo } = setup(t, "work.txt");
  const spy = join(repo, "../spy");
  const seen = join(repo, "../seen");
  mkdirSync(spy);
  writeFileSync(
    join(spy, "python3"),
    `#!/bin/sh\necho "\${CLAUDE_CODE_OAUTH_TOKEN-absent}" >> ${seen}\nPATH="${process.env.PATH}" exec python3 "$@"\n`,
    { mode: 0o755 },
  );
  process.env.PATH = `${spy}:${process.env.PATH}`;
  process.env.CLAUDE_CODE_OAUTH_TOKEN = "synthetic";
  await updateBranch(async (folder) => {
    writeFileSync(join(folder, "pr", "work.txt"), "work\nmain\n");
    return "Done.";
  });
  assert.equal(readFileSync(seen, "utf8"), "absent\nabsent\n");
});
