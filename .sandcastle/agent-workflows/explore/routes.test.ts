import { execFileSync } from "node:child_process";
import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";
import { describe, expect, it } from "vitest";
import { explorePlanSchema } from "./plan-schema";

const root = path.resolve(import.meta.dirname, "../../..");
const read = (file: string) => fs.readFileSync(path.join(root, file), "utf8");
const workflow = read(".github/workflows/agent-explore.yml");
const prompt = read(".sandcastle/agent-workflows/explore/prompt.md").replace(/\s+/g, " ");

const step = (name: string) => {
  const block = workflow.split(`- name: ${name}\n`)[1]!.split("run: |\n")[1]!;
  return block.split(/\n(?! {10}|\n)/)[0]!.replace(/^ {10}/gm, "");
};

const cases = [
  { asked: "align the button, do it", tag: "easy-call" },
  { asked: "only research how to align the button", tag: "needs-a-human", route: "requested-step" },
  { asked: "prototype the alignment before I choose", tag: "needs-a-human", route: "requested-step" },
  { asked: "align the button left or right?", tag: "needs-a-human", route: "grill-with-docs" },
  { asked: "new layout, then the buttons that depend on it", tag: "needs-a-human", route: "wayfinder" },
  { asked: "align the button and publish, no permission given", tag: "needs-a-human", route: "grill-with-docs" },
];

const apply = (issues: object[]) => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "explore-"));
  try {
    fs.writeFileSync(path.join(dir, "plan.json"), JSON.stringify({ issues }));
    const fakes = 'gh() { echo "$*" >> "$CALLS"; }\npython3() { :; }\n';
    for (const name of ["Check the plan", "Apply the plan"]) {
      execFileSync("bash", ["-e", "-c", fakes + step(name).replaceAll("/tmp/", `${dir}/`)], {
        env: {
          ...process.env,
          BATCH: JSON.stringify(cases.map((_, index) => index + 1)),
          PLAN: JSON.stringify({ issues }),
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
    const edits = apply(plan.issues).filter((call) => call.startsWith("issue edit "));
    const labelled = (label: string) =>
      edits.filter((call) => call.endsWith(`--add-label ${label}`)).map((call) => Number(call.split(" ")[2]));

    expect(labelled("agent:implement")).toEqual([1]);
    expect(labelled("needs-a-human")).toEqual([2, 3, 4, 5, 6]);
  });
});

describe("the explore prompt", () => {
  it("names every route the schema takes", () => {
    for (const route of ["requested-step", "grill-with-docs", "wayfinder"]) {
      expect(prompt).toContain(`- \`${route}\`:`);
    }
  });

  it.each([
    "explicit ask for a mock, a prototype, research, a comparison or an interview",
    "It authorizes that step, never the product.",
    "A clear objective does not skip it",
    "A step you would merely suggest is not a requested step.",
    "what was asked for is the change itself",
    "permission to do it is missing",
    "is no reason to ask a question",
    "never what the issue or its comments already answer",
    "labelling `agent:implement` would build the product",
  ])("keeps the rule: %s", (rule) => expect(prompt).toContain(rule));
});
