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

  it("shows the model that needs-a-human requires a route", () => {
    const prompt = extractionPrompt("plan", explorePlanSchema);
    const schema = JSON.parse(prompt.split("```json\n")[1]!.split("\n```")[0]!);
    const routed = schema.properties.issues.items.oneOf.find((entry: any) => entry.properties.route);
    expect(routed.properties.tag.const).toBe("needs-a-human");
    expect(routed.required).toContain("route");
  });
});
