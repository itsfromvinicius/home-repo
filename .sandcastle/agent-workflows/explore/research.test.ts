import { describe, expect, it } from "vitest";
import { researchPlanSchema } from "./research-schema";
import { explorePlanSchema } from "./plan-schema";
import { signals } from "./tools";
import { sessions } from "./batch";

describe("research", () => {
  const base = { number: 4, comment: "resultado" };
  const step = {
    ...base,
    tag: "step",
    kind: "research",
    route: "requested-step",
    material: {
      question: "qual",
      method: "consulta",
      commands: "git log",
      data: "dado",
      result: "resultado",
      limits: "limite",
      learning: { kind: "none" },
    },
  };
  it("only accepts research, not implementation, another route or a second target", () => {
    expect(researchPlanSchema.safeParse({ issues: [step] }).success).toBe(true);
    for (const issues of [
      [{ ...base, tag: "easy-call" }],
      [{ ...step, kind: "benchmark" }],
      [step, step],
      [{ ...step, material: { ...step.material, html: "x" } }],
    ]) {
      expect(researchPlanSchema.safeParse({ issues }).success).toBe(false);
    }
    expect(explorePlanSchema.safeParse({ issues: [{ ...base, tag: "research" }] }).success).toBe(true);
  });
  it("uses two slots and only trusts explicit provider quota events", () => {
    expect(sessions).toBe(2);
    expect(
      signals(
        JSON.stringify({ type: "rate_limit_event", rate_limit_info: { status: "rejected", resetsAt: 1800000000 } }),
      ),
    ).toEqual([{ quota: true, reset: 1800000000 }]);
    for (const event of [
      { type: "assistant", error: "rate_limit" },
      { type: "rate_limit_event", rate_limit_info: { status: "rejected" } },
    ]) {
      expect(signals(JSON.stringify(event))).toEqual([{ quota: true }]);
    }
    for (const event of [
      { type: "user", error: "rate_limit" },
      { type: "rate_limit_event", rate_limit_info: { status: "allowed_warning" } },
      { type: "result", result: "rate_limit" },
    ]) {
      expect(signals(JSON.stringify(event))).toEqual([]);
    }
  });
});
