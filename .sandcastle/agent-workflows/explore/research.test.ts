import { describe, expect, it } from "vitest";
import { researchPlanSchema } from "./research-schema";
import { explorePlanSchema } from "./plan-schema";
import { signals } from "./tools";
import { checked, sessions } from "./batch";

describe("research", () => {
  const base = { number: 4, comment: "resultado" };
  const step = {
    number: 4,
    resumo: "resultado",
    texto: "# Nota\n\nVeja [fonte](https://example.org).",
    learning: { kind: "none" as const },
  };
  it("only accepts research, not implementation, another route or a second target", () => {
    expect(researchPlanSchema.safeParse({ issues: [step] }).success).toBe(true);
    for (const issues of [
      [{ ...base, tag: "easy-call" }],
      [{ ...step, kind: "benchmark" }],
      [step, step],
      [{ ...step, texto: " " }],
      [{ ...step, resumo: "x".repeat(801) }],
      [{ ...step, html: "x" }],
      [{ ...step, learning: undefined }],
      [{ ...step, learning: { kind: "technical", change: "duas\nlinhas" } }],
    ]) {
      expect(researchPlanSchema.safeParse({ issues }).success).toBe(false);
    }
    expect(explorePlanSchema.safeParse({ issues: [{ ...base, tag: "research" }] }).success).toBe(false);
  });
  it("passes the complete note through the batch to the publisher", () => {
    const plan = { issues: [step] };
    expect(checked(4, plan, "agent:research")).toEqual({
      number: 4,
      tag: "step",
      route: "requested-step",
      kind: "research",
      comment: step.resumo,
      material: { texto: step.texto, learning: step.learning },
    });
    expect(checked(5, plan, "agent:research")).toBeUndefined();
    expect(checked(4, plan, "agent:explore")).toBeUndefined();
  });
  it("never delegates a bug without both reproduction and an observed failure", () => {
    const bug = {
      ...base,
      tag: "easy-call",
      reproduction: "test",
      observed: "fail",
      comment: "scripts/fabrica/entrada.py:12",
    };
    const check = (entry: object) => checked(4, { issues: [entry] }, "agent:triage");
    expect(check(bug)?.comment).toContain("Observado: fail");
    expect(check({ ...bug, comment: "src/nonexistent.py:1" })).toBeUndefined();
    expect(check({ ...bug, comment: "scripts/fabrica/entrada.py:999999" })).toBeUndefined();
    expect(check({ ...bug, observed: " " })).toBeUndefined();
    expect(check({ ...bug, reproduction: "" })).toBeUndefined();
    expect(check({ ...base, tag: "blocked" })?.tag).toBe("blocked");
    expect(check(step)).toBeUndefined();
  });
  it("keeps the complete HTML only on the prototype path", () => {
    const proto = { number: 4, resumo: "Qual?", html: "<button>Sim</button>" };
    const plan = { issues: [proto] };
    expect(checked(4, { issues: [{ ...proto, html: "  \n " }] }, "agent:prototype")).toBeUndefined();
    expect(checked(4, plan, "agent:prototype")).toMatchObject({ kind: "prototype", material: { html: proto.html } });
    expect(checked(4, plan, "agent:research")).toBeUndefined();
    expect(checked(4, { issues: [step] }, "agent:prototype")).toBeUndefined();
  });
  it("requires protocol, commands, raw data, numbers and limits", () => {
    const raw = {
      protocol: "once",
      commands: "wc",
      data: " 3\n",
      result: "3 B",
      limits: "once",
      learning: { kind: "none" },
    };
    const measure = (fields: object) =>
      checked(4, { issues: [{ number: 4, resumo: "3 B", ...fields }] }, "agent:benchmark");
    expect(measure(raw)).toMatchObject({ kind: "benchmark", material: raw });
    for (const key of Object.keys(raw)) expect(measure({ ...raw, [key]: " " })).toBeUndefined();
    expect(measure({ ...raw, result: "fast" })).toBeUndefined();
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
