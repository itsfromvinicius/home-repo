import { describe, expect, it } from "vitest";
import { extractionPrompt } from "../shared/extraction-prompt";
import { explorePlanSchema } from "./plan-schema";

const accepts = (entry: object) =>
  explorePlanSchema.safeParse({ issues: [{ number: 1, comment: "c", ...entry }] }).success;

describe("explorePlanSchema", () => {
  it("takes needs-a-human only with a known route", () => {
    expect(accepts({ tag: "needs-a-human", route: "grill-with-docs" })).toBe(true);
    expect(accepts({ tag: "needs-a-human", route: "wayfinder" })).toBe(true);
    expect(accepts({ tag: "needs-a-human", route: "requested-step" })).toBe(true);
    expect(accepts({ tag: "needs-a-human", route: "wayfinder", duplicate_of: 2 })).toBe(true);
    expect(accepts({ tag: "needs-a-human" })).toBe(false);
    expect(accepts({ tag: "needs-a-human", route: "grilling" })).toBe(false);
  });

  it("refuses a route on any other tag", () => {
    for (const tag of ["easy-call", "blocked"]) {
      expect(accepts({ tag })).toBe(true);
      expect(accepts({ tag, route: "requested-step" })).toBe(false);
      expect(accepts({ tag, route: "grill-with-docs" })).toBe(false);
    }
  });

  it("refuses a duplicate whose verdict is not the survivor's", () => {
    const change = { tag: "easy-call" };
    const step = { tag: "needs-a-human", route: "requested-step" };
    const talk = { tag: "needs-a-human", route: "grill-with-docs" };
    const pair = (survivor: object, duplicate: object) =>
      explorePlanSchema.safeParse({
        issues: [
          { number: 2, comment: "x", duplicate_of: 1, ...duplicate },
          { number: 1, comment: "x", ...survivor },
        ],
      });

    for (const same of [change, step, talk, { tag: "blocked" }]) expect(pair(same, same).success).toBe(true);
    expect(pair(change, step).success).toBe(false);
    expect(pair(step, change).success).toBe(false);
    expect(pair(talk, step).success).toBe(false);
    expect(pair(change, { tag: "blocked" }).success).toBe(false);

    const [problem] = pair(change, step).error!.issues;
    expect(problem!.path).toEqual(["issues", 0, "duplicate_of"]);
    expect(problem!.message).toContain("#2 (needs-a-human / requested-step) cannot be a duplicate of #1 (easy-call)");
    expect(problem!.message).toContain("leave duplicate_of out and keep both verdicts");
  });

  it("shows the model that needs-a-human requires a route", () => {
    const prompt = extractionPrompt("plan", explorePlanSchema);
    const schema = JSON.parse(prompt.split("```json\n")[1]!.split("\n```")[0]!);
    const routed = schema.properties.issues.items.oneOf.find((entry: any) => entry.properties.route);
    expect(routed.properties.tag.const).toBe("needs-a-human");
    expect(routed.required).toContain("route");
    expect(routed.properties.route.description).toContain("authorizes the step and not the product");
    for (const entry of schema.properties.issues.items.oneOf) {
      expect(entry.properties.duplicate_of.description).toContain(
        "asks for a step and one that asks for the change itself are never duplicates",
      );
    }
  });
});
