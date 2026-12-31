import { execFileSync } from "node:child_process";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { describe, expect, it } from "vitest";
import { checked } from "./batch";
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
  { asked: "align the button left or right?", tag: "needs-a-human", route: "grill-with-docs" },
  { asked: "new layout, then the buttons that depend on it", tag: "needs-a-human", route: "wayfinder" },
  { asked: "align the button and publish, no permission given", tag: "needs-a-human", route: "grill-with-docs" },
];

const apply = <T extends { number: number }>(issues: T[], stage = "agent:explore", selector = "") => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "explore-"));
  try {
    fs.mkdirSync(path.join(dir, "incoming"));
    fs.writeFileSync(path.join(dir, "incoming", "plan.json"), JSON.stringify({ issues }));
    const fakes =
      'gh() { echo "$*" >> "$CALLS"; if [[ "$4" == --body-file ]]; then echo "$(<"$5")" >> "$CALLS"; fi; }\npython3() { echo "$*" >> "$CALLS"; }\n';
    for (const name of ["Check the plan", "Apply the plan"]) {
      execFileSync("bash", ["-e", "-c", fakes + step(name).replaceAll("/tmp/", `${dir}/`)], {
        env: {
          PATH: process.env.PATH,
          GH_REPO: "owner/repo",
          ETAPA: stage,
          FABRICA_SELETOR: selector,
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

describe("synthetic tickets through the real publisher with a fake GitHub", () => {
  const cases = [
    [
      "triage",
      {
        tag: "easy-call",
        reproduction: "run test",
        observed: "500",
        comment: "Erro em scripts/fabrica/entrada.py:12.",
      },
      "agent:implement",
      "Observado: 500",
    ],
    [
      "triage",
      { tag: "needs-a-human", route: "duplicate", original: 7, comment: "Mesmo erro ao salvar." },
      "needs-a-human",
      "[#7](https://github.com/owner/repo/issues/7)",
    ],
    [
      "triage",
      { tag: "needs-a-human", route: "product-decision", comment: "Manter o rascunho?" },
      "needs-a-human",
      "Decisão de produto",
    ],
    [
      "triage",
      { tag: "needs-a-human", route: "owner-question", comment: "Qual tela você usou?" },
      "needs-a-human",
      "Pergunta ao dono",
    ],
    [
      "triage",
      { tag: "blocked", comment: "Falta o arquivo de entrada." },
      "agent:blocked",
      "Falta o arquivo de entrada.",
    ],
    ["explore", { tag: "easy-call", comment: "Corrigir a grafia do título." }, "agent:implement", "Corrigir a grafia"],
    [
      "explore",
      { tag: "needs-a-human", route: "grill-with-docs", comment: "Qual nome usar?" },
      "needs-a-human",
      "grill-with-docs",
    ],
    [
      "explore",
      { tag: "needs-a-human", route: "wayfinder", comment: "A migração depende da política." },
      "needs-a-human",
      "wayfinder",
    ],
    ["explore", { tag: "blocked", comment: "O filtro já existe." }, "agent:blocked", "Não seguir: O filtro já existe."],
  ] as const;
  it.each(cases)("%s: %o", (stage, result, label, expected) => {
    const name = "agent:" + stage;
    const entry = checked(12, { issues: [{ number: 12, ...result }] }, name);
    expect(entry).toBeDefined();
    const calls = apply([entry!], name);
    expect(calls.filter((call) => call.startsWith("-m scripts.fabrica.estado issue "))).toEqual([
      "-m scripts.fabrica.estado issue 12 " + label,
    ]);
    expect(calls.join("\n")).toContain(expected);
    expect(calls.join("\n")).not.toContain("state=closed");
  });

  it("refuses a duplicate without another ticket or a no-go without a reason", () => {
    const check = (fields: object) =>
      checked(
        12,
        { issues: [{ number: 12, comment: "Igual.", tag: "needs-a-human", route: "duplicate", ...fields }] },
        "agent:triage",
      );
    expect(check({})).toBeUndefined();
    expect(check({ original: 12 })).toBeUndefined();
    expect(checked(12, { issues: [{ number: 12, comment: " ", tag: "blocked" }] }, "agent:explore")).toBeUndefined();
  });
});

describe("idea requests", () => {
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
    expect(labelled("needs-a-human")).toEqual([2, 3, 4]);
    expect(apply(plan.issues).filter((call) => call.includes("scripts.fabrica.etapa"))).toEqual([]);
  });
});

describe("an interview needing an answer next to the change itself", () => {
  const change = { number: 1, comment: "align the button", tag: "easy-call" };
  const step = { number: 2, comment: "interview me first", tag: "needs-a-human", route: "grill-with-docs" };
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

  it("cannot do another stage or hand off research", () => {
    for (const kind of ["research", "comparison", "benchmark", "prototype"]) {
      expect(accepts({ kind })).toBe(false);
      expect(() => apply([{ ...entry, kind }])).toThrow();
    }
    expect(() => apply([{ ...entry, tag: "easy-call" }])).toThrow();
    expect(() => apply([{ ...entry, route: "wayfinder" }])).toThrow();
  });
});

it("only selects among the three paths and leans to the interview", () => {
  for (const word of ["grill-with-docs", "wayfinder", "easy-call"]) expect(prompt).toContain(word);
  expect(prompt).toContain("When in doubt between easy-call and an interview, choose the interview.");
});

it.each([
  ["grill-with-docs", "ligada", "agent:grilling"],
  ["wayfinder", "ligada", "agent:wayfinder"],
  ["wayfinder", "desligada", undefined],
])("chains %s with the switch %s", (route, selector, label) => {
  const calls = apply([{ number: 1, comment: "Decidir", tag: "needs-a-human", route }], "agent:explore", selector);
  expect(calls.filter((call) => call.includes(" entrevistar "))).toEqual(
    label ? [`-m scripts.fabrica.estado issue 1 entrevistar ${label}`] : [],
  );
  expect(calls.includes("-m scripts.fabrica.estado issue 1 needs-a-human")).toBe(!label);
});
