import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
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
let warn: ReturnType<typeof vi.spyOn>;

const git = (...args: string[]) => execFileSync("git", args, { cwd: repo, encoding: "utf8", stdio: "pipe" }).trim();
const commit = (file: string, text: string) => {
  writeFileSync(join(repo, file), `${text}\n`);
  git("add", file);
  git("commit", "-qm", text);
};

beforeEach(() => {
  vi.resetModules();
  run.mockReset();
  warn = vi.spyOn(console, "warn").mockImplementation(() => {});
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
  claudeCode.mockReturnValue({
    buildPrintCommand: () => ({ command: "claude --print", stdin: "prompt" }),
    parseStreamLine: () => [],
  });
  process.chdir(repo);
});

afterEach(() => {
  process.chdir(cwd);
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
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
  expect(run.mock.calls[0]![0].name).toBe("implement");
  expect(options.name).toBe("implement (conflict)");
  expect(warn).not.toHaveBeenCalled();
});

it("tells the session which files stopped and what to do with them", async () => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(0);
  run.mockImplementation(async ({ resumeSession }) => {
    if (!resumeSession) {
      commit("other.txt", "from agent");
      commit("shared.txt", "from agent");
      moveMain("other.txt");
      moveMain("shared.txt");
      vi.setSystemTime(33 * 60_000);
    }
    return { iterations: [{ sessionId: "session-1" }] };
  });
  try {
    await import("./implement");
  } finally {
    vi.useRealTimers();
  }

  expect(run).toHaveBeenCalledTimes(2);
  expect(run.mock.calls[1]![0].agent.buildPrintCommand({})).toEqual({
    command: "timeout -k 10s 180s claude --print",
    stdin: "prompt",
  });
  expect(run.mock.calls[0]![0].agent.buildPrintCommand({}).command).toBe("claude --print");
  expect(run.mock.calls[1]![0].prompt).toBe(
    [
      "The main branch moved. The workflow started merging it into your branch and git stopped on: other.txt, shared.txt.",
      "Resolve every conflict keeping the intent of both sides; you know what you meant to do.",
      "Edit the files with the Edit tool, `git add` them and `git commit`. Do not abort or reset the merge.",
      "Then run again the tests of the files you touched, and commit any fix.",
      "Update in /tmp/pr-body.md every commit SHA that names your final commit.",
      "If the two sides require opposite product behaviour, or you cannot resolve safely, stop without committing.",
      "The session is still cut off at 1970-01-01 00:38 UTC.",
    ].join("\n"),
  );
  expect(readFileSync(note(), "utf8")).toBe(
    "A PR abriu em conflito com a main: o implementador não concluiu a junção porque a junção ficou sem commit (arquivos em conflito: other.txt, shared.txt). O commit dele está guardado e o `agent:update-branch` foi pedido.\n",
  );
});

it("does not resume without a session to resume", async () => {
  run.mockImplementation(async () => {
    commit("shared.txt", "from agent");
    moveMain("shared.txt");
    return { iterations: [] };
  });
  await import("./implement");

  expect(run).toHaveBeenCalledTimes(1);
  expect(warn).not.toHaveBeenCalled();
  expect(existsSync(note())).toBe(true);
});

it("keeps a conflict inside .github away from the model and says why", async () => {
  mkdirSync(join(repo, ".github"));
  run.mockImplementation(async () => {
    commit(".github/x.yml", "from agent");
    git("checkout", "-q", "main");
    mkdirSync(join(repo, ".github"), { recursive: true });
    commit(".github/x.yml", "from main");
    git("push", "-q", "origin", "main");
    git("checkout", "-q", "agent");
    return { iterations: [{ sessionId: "session-1" }] };
  });
  await import("./implement");

  expect(run).toHaveBeenCalledTimes(1);
  expect(readFileSync(note(), "utf8")).toContain("há conflito dentro de `.github`");
});

it("replaces whatever the session left where the note goes", async () => {
  mkdirSync(note());
  implementer("shared.txt", () => {});
  await import("./implement");

  expect(readFileSync(note(), "utf8")).toContain("A PR abriu em conflito");
});

it("only warns when main cannot be joined", async () => {
  vi.stubEnv("FABRICA_BASE", join(root, "missing"));
  implementer("shared.txt", () => {});
  await import("./implement");

  expect(warn).toHaveBeenCalledWith(expect.stringContaining("::warning::Could not join main before the pull request"));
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
  if (_ === "is cut off") {
    expect(warn).toHaveBeenCalledWith("::warning::The conflict resolution did not finish: Error: aborted");
  }
  expect(readFileSync(note(), "utf8")).toContain("a junção ficou sem commit (arquivos em conflito: shared.txt)");
});

it("does not call the model again without a conflict", async () => {
  implementer("other.txt", () => {});
  await import("./implement");

  expect(run).toHaveBeenCalledTimes(1);
  expect(git("log", "-1", "--format=%s")).toBe("from agent");
  expect(existsSync(note())).toBe(false);
  expect(warn).not.toHaveBeenCalled();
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
