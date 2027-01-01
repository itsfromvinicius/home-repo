import { execFileSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const { claudeCode, run } = vi.hoisted(() => ({ claudeCode: vi.fn(), run: vi.fn() }));

vi.mock("@ai-hero/sandcastle", () => ({ claudeCode, run }));
vi.mock("@ai-hero/sandcastle/sandboxes/no-sandbox", () => ({ noSandbox: vi.fn() }));

const cwd = process.cwd();
let root: string;
let repo: string;
let out: string;
let base: string;

const git = (...args: string[]) => execFileSync("git", args, { cwd: repo, encoding: "utf8", stdio: "pipe" }).trim();
const commit = (file: string, text: string) => {
  writeFileSync(join(repo, file), `${text}\n`);
  git("add", file);
  git("commit", "-qm", text);
};

beforeEach(() => {
  vi.resetModules();
  run.mockReset();
  root = mkdtempSync(join(tmpdir(), "conflict-"));
  repo = join(root, "work");
  out = join(root, "out");
  execFileSync("git", ["init", "-q", "-b", "main", repo]);
  execFileSync("git", ["init", "-q", "--bare", join(root, "remote.git")]);
  execFileSync("mkdir", [out]);
  git("config", "user.name", "Test");
  git("config", "user.email", "test@example.org");
  git("remote", "add", "origin", join(root, "remote.git"));
  commit("shared.txt", "start");
  base = git("rev-parse", "HEAD");
  git("push", "-q", "origin", "main");
  git("checkout", "-qb", "agent");
  vi.stubEnv("GITHUB_SHA", base);
  vi.stubEnv("GITHUB_REPOSITORY", "itsfromvinicius/home-repo");
  vi.stubEnv("CLAUDE_CODE_OAUTH_TOKEN", "test-token");
  vi.stubEnv("BASE_REF", "main");
  vi.stubEnv("OUTPUT_DIR", out);
  vi.stubEnv("FABRICA_BASE", join(import.meta.dirname, "../../.."));
  claudeCode.mockReturnValue({ parseStreamLine: () => [] });
  process.chdir(repo);
});

afterEach(() => {
  process.chdir(cwd);
  vi.unstubAllEnvs();
  rmSync(root, { recursive: true, force: true });
});

const moveMain = (file: string) => {
  git("checkout", "-q", "main");
  commit(file, "from main");
  git("push", "-q", "origin", "main");
  git("checkout", "-q", "agent");
};

const implementer = (mainFile: string, resolve: () => void) =>
  run.mockImplementation(async ({ resumeSession }) => {
    if (resumeSession) resolve();
    else {
      commit("shared.txt", "from agent");
      moveMain(mainFile);
    }
    return { iterations: [{ sessionId: "session-1" }] };
  });

const note = () => join(out, "conflito.md");

it("has the same implementer session resolve a conflict on the same line", async () => {
  implementer("shared.txt", () => commit("shared.txt", "from agent\nfrom main"));
  await import("./implement");

  expect(run).toHaveBeenCalledTimes(2);
  const [options] = run.mock.calls[1]!;
  expect(options.resumeSession).toBe("session-1");
  expect(options.prompt).toContain("git stopped on: shared.txt.");
  expect(options.signal).toBeInstanceOf(AbortSignal);
  expect(readFileSync(join(repo, "shared.txt"), "utf8")).toBe("from agent\nfrom main\n");
  expect(() => git("merge-base", "--is-ancestor", "origin/main", "HEAD")).not.toThrow();
  expect(existsSync(note())).toBe(false);
});

it.each([
  ["gives up", () => {}],
  [
    "is cut off",
    () => {
      throw new Error("aborted");
    },
  ],
])("keeps the commit and writes the reason when the implementer %s", async (_, resolve) => {
  implementer("shared.txt", resolve);
  await import("./implement");

  expect(git("log", "-1", "--format=%s")).toBe("from agent");
  expect(git("status", "--porcelain")).toBe("");
  expect(readFileSync(note(), "utf8")).toContain("a junção ficou sem commit (arquivos em conflito: shared.txt)");
});

it("does not call the model again without a conflict", async () => {
  implementer("other.txt", () => {});
  await import("./implement");

  expect(run).toHaveBeenCalledTimes(1);
  expect(git("log", "-1", "--format=%s")).toBe("from agent");
  expect(existsSync(note())).toBe(false);
});

it("does not start a resolution that cannot fit before the deadline", async () => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(0);
  run.mockImplementation(async () => {
    commit("shared.txt", "from agent");
    moveMain("shared.txt");
    vi.setSystemTime(34 * 60_000);
    return { iterations: [{ sessionId: "session-1" }] };
  });
  try {
    await import("./implement");
  } finally {
    vi.useRealTimers();
  }

  expect(run).toHaveBeenCalledTimes(1);
  expect(git("log", "-1", "--format=%s")).toBe("from agent");
  expect(readFileSync(note(), "utf8")).toContain("A PR abriu em conflito com a main");
});
