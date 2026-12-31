import { execFileSync } from "node:child_process";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { describe, expect, it } from "vitest";
import { explorePlanSchema } from "./plan-schema";

const root = path.resolve(import.meta.dirname, "../../..");
const read = (file: string) => fs.readFileSync(path.join(root, file), "utf8");
const workflow = read(".github/workflows/agent-etapa.yml");
const prompt = read(".sandcastle/agent-workflows/explore/prompt.md").replace(/\s+/g, " ");

const step = (name: string) => {
  const block = workflow.split(`- name: ${name}\n`)[1]!.split("run: |\n")[1]!;
  return block.split(/\n(?! {10}|\n)/)[0]!.replace(/^ {10}/gm, "");
};

const material = {
  question: "Qual tamanho?",
  method: "Medir",
  commands: "wc -c",
  data: "3 exemplo",
  result: "3 bytes",
  limits: "Uma amostra",
  learning: { kind: "none" },
};
const cases = [
  { asked: "align the button, do it", tag: "easy-call" },
  { asked: "only research how to align the button", tag: "step", route: "requested-step", kind: "research", material },
  {
    asked: "prototype the alignment before I choose",
    tag: "step",
    route: "requested-step",
    kind: "prototype",
    material: { ...material, html: "<button>OK</button>" },
  },
  { asked: "align the button left or right?", tag: "needs-a-human", route: "grill-with-docs" },
  { asked: "new layout, then the buttons that depend on it", tag: "needs-a-human", route: "wayfinder" },
  { asked: "align the button and publish, no permission given", tag: "needs-a-human", route: "grill-with-docs" },
];

const apply = <T extends { number: number }>(issues: T[]) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "explore-"));
  try {
    fs.mkdirSync(path.join(dir, "incoming"));
    fs.writeFileSync(path.join(dir, "incoming", "plan.json"), JSON.stringify({ issues }));
    const fakes = 'gh() { echo "$*" >> "$CALLS"; }\npython3() { echo "$*" >> "$CALLS"; }\n';
    for (const name of ["Check the plan", "Apply the plan"]) {
      execFileSync("bash", ["-e", "-c", fakes + step(name).replaceAll("/tmp/", `${dir}/`)], {
        env: {
          PATH: process.env.PATH,
          GH_REPO: "owner/repo",
          VERSOES: JSON.stringify(Object.fromEntries(issues.map(({ number }) => [number, "a".repeat(64)]))),
          RUN_URL: "https://example.invalid/run",
          BATCH: JSON.stringify(issues.map(({ number }) => number).sort((a, b) => a - b)),
          RUNNER_TEMP: dir,
          CALLS: path.join(dir, "calls"),
          GITHUB_OUTPUT: path.join(dir, "output"),
        },
        stdio: "pipe",
      });
    }
    return fs.readFileSync(path.join(dir, "calls"), "utf8").split("\n");
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
};

describe("the six synthetic requests", () => {
  const plan = explorePlanSchema.parse({
    issues: cases.map(({ asked, ...verdict }, index) => ({ number: index + 1, comment: asked, ...verdict })),
  });

  it("hand only the authorized change to the implementer", () => {
    const calls = apply(plan.issues);
    expect(calls.filter((call) => call === "-m scripts.fabrica.entrada vigente")).toHaveLength(plan.issues.length);
    const edits = calls.filter((call) => call.startsWith("-m scripts.fabrica.estado issue "));
    const labelled = (label: string) =>
      edits.filter((call) => call.endsWith(` ${label}`)).map((call) => Number(call.split(" ")[3]));

    expect(labelled("agent:implement")).toEqual([1]);
    expect(labelled("needs-a-human")).toEqual([4, 5, 6]);
    expect(apply(plan.issues).filter((call) => call.includes("scripts.fabrica.etapa"))).toEqual([
      "-m scripts.fabrica.etapa 2",
      "-m scripts.fabrica.etapa 3",
    ]);
  });
});

describe("an interview needing an answer next to the change itself", () => {
  const change = { number: 1, comment: "align the button", tag: "easy-call" };
  const step = { number: 2, comment: "interview me first", tag: "needs-a-human", route: "requested-step" };
  const run = (...issues: object[]) => apply(explorePlanSchema.parse({ issues }).issues);

  it("is never closed onto the change, which would build it", () => {
    expect(() => run(change, { ...step, duplicate_of: 1 })).toThrow("cannot be a duplicate");
  });

  it("stays open and stopped when both survive", () => {
    const calls = run(change, step);
    expect(calls).toContain("-m scripts.fabrica.estado issue 2 needs-a-human");
    expect(calls.join("\n")).not.toContain("state=closed");
  });

  it("closes onto the same step without reaching the implementer", () => {
    const calls = run({ ...step, number: 1 }, { ...step, duplicate_of: 1 });
    expect(calls).toContain("-m scripts.fabrica.estado issue 1 needs-a-human");
    expect(calls).toContain(
      "api --method PATCH repos/owner/repo/issues/2 -f state=closed -f state_reason=duplicate --silent",
    );
    expect(calls.some((call) => call.endsWith(" agent:implement"))).toBe(false);
  });
});

describe("step material", () => {
  const entry = { tag: "step", route: "requested-step", kind: "research", material, number: 1, comment: "3 bytes" };
  const accepts = (fields: object) => explorePlanSchema.safeParse({ issues: [{ ...entry, ...fields }] }).success;

  it("stops before transferring raw material on a privacy refusal", () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), "step-"));
    try {
      fs.writeFileSync(path.join(dir, "plan.json"), JSON.stringify({ issues: [entry] }));
      const check = 'python3() { if [[ "${@: -1}" == */etapas.txt ]]; then return 1; fi; }\n';
      const run = () =>
        execFileSync("bash", ["-e", "-c", check + step("Hand the plan to the apply job")], {
          env: { PATH: process.env.PATH, RUNNER_TEMP: dir, GITHUB_OUTPUT: path.join(dir, "output") },
          stdio: "pipe",
        });
      expect(run).toThrow();
      expect(fs.readFileSync(path.join(dir, "etapas.txt"), "utf8")).toContain(material.data);
      expect(fs.existsSync(path.join(dir, "output"))).toBe(false);
      fs.writeFileSync(path.join(dir, "plan.json"), JSON.stringify({ issues: [{ number: 1, tag: "easy-call" }] }));
      run();
      expect(fs.existsSync(path.join(dir, "output"))).toBe(false);
      expect(fs.readFileSync(path.join(dir, "plan.json"), "utf8")).toContain("easy-call");
    } finally {
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });

  it("requires the complete work, and HTML only for a prototype", () => {
    for (const kind of ["research", "comparison", "benchmark"]) expect(accepts({ kind })).toBe(true);
    const raw = "  title\n  value\n";
    const parsed = explorePlanSchema.parse({ issues: [{ ...entry, material: { ...material, data: raw } }] });
    expect(parsed.issues[0]).toMatchObject({ material: { data: raw } });
    expect(accepts({ kind: "prototype" })).toBe(false);
    expect(accepts({ material: { ...material, html: "x" } })).toBe(false);
    for (const field of Object.keys(material)) expect(accepts({ material: { ...material, [field]: "" } })).toBe(false);
    expect(accepts({ tag: "easy-call" })).toBe(false);
    expect(() => apply([{ ...entry, tag: "easy-call" }])).toThrow();
    expect(() => apply([{ ...entry, route: "wayfinder" }])).toThrow();
    expect(accepts({ route: "grill-with-docs" })).toBe(false);
  });
});

describe("the explore prompt", () => {
  it("names every route the schema takes", () => {
    for (const route of ["requested-step", "grill-with-docs", "wayfinder"]) {
      expect(prompt).toContain(`- \`${route}\`:`);
    }
  });

  it.each([
    "explicit ask for a mock, a prototype, research, a comparison, a benchmark or an interview before, or instead of, the change.",
    "Only a mock or interview requiring the owner's answer waits as `needs-a-human`.",
    "permission to do it is missing, a mock or interview needs an answer, or",
    "names its route, as `requested-step`, `grill-with-docs` or `wayfinder`",
    "An issue that asks for a step (see VERDICT) and one that asks for the change itself are never duplicates",
    "A plan whose duplicate has another tag or route than its survivor is refused.",
    "It authorizes that step, never the product.",
    "A clear objective does not skip it",
    "A step you would merely suggest is not a requested step.",
    "what was asked for is the change itself",
    "is no reason to ask a question",
    "DO the requested work now",
    "data including raw outputs",
    "never what the issue or its comments already answer",
    "labelling `agent:implement` would build the product",
  ])("keeps the rule: %s", (rule) => expect(prompt).toContain(rule));
});
