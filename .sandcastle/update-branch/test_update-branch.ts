import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test, type TestContext } from "node:test";
import { updateBranch } from "./update-branch.ts";

function git(...args: string[]) {
  return execFileSync("git", args, { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] }).trim();
}

function setup(t: TestContext, file: string) {
  const previous = process.cwd();
  const env = { ...process.env };
  const repo = mkdtempSync(join(tmpdir(), "update-branch-"));
  t.after(() => {
    process.env = env;
    process.chdir(previous);
    rmSync(repo, { recursive: true, force: true });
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
  Object.assign(process.env, { HEAD_SHA: head, BASE_SHA: base, BASE_REF: "main", BRANCH: "work", OUTPUT_DIR: repo });
  return { head, base };
}

test("clean merge keeps exact parents without starting the agent", async (t) => {
  const { head, base } = setup(t, "main.txt");
  await updateBranch(() => assert.fail("clean merge must not start an agent"));
  assert.equal(git("show", "-s", "--format=%P", "HEAD"), `${head} ${base}`);
  assert.equal(readFileSync("should_push.txt", "utf8"), "true");
  assert.match(readFileSync("comment.md", "utf8"), /no conflicts/);
});

test("up to date cannot push", async (t) => {
  const { head } = setup(t, "main.txt");
  process.env.BASE_SHA = head;
  await updateBranch(() => assert.fail("up to date must not start an agent"));
  assert.equal(git("rev-parse", "HEAD"), head);
  assert.equal(readFileSync("should_push.txt", "utf8"), "false");
});

test("real conflict is never sent to the agent in limpas mode", async (t) => {
  setup(t, "work.txt");
  process.env.FABRICA_ATUALIZA = "limpas";
  await assert.rejects(
    updateBranch(() => assert.fail("limpas must not start an agent")),
    /need the tudo mode/,
  );
  assert.throws(() => readFileSync("should_push.txt"), { code: "ENOENT" });
});

test("a real conflict can be resolved and reported", async (t) => {
  const { base, head } = setup(t, "work.txt");
  process.env.FABRICA_ATUALIZA = "tudo";
  await updateBranch(async () => {
    assert.equal(git("diff", "--name-only", "--diff-filter=U"), "work.txt");
    writeFileSync("work.txt", "work\nmain\n");
    git("add", "work.txt");
    git("commit", "-qm", "Merge both changes");
    return "Both changes were kept.";
  });
  assert.equal(git("show", "-s", "--format=%P", "HEAD"), `${head} ${base}`);
  assert.equal(readFileSync("comment.md", "utf8"), "Both changes were kept.");
  assert.equal(readFileSync("should_push.txt", "utf8"), "true");
});
