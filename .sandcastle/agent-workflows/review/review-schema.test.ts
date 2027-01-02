import { describe, expect, it } from "vitest";
import { z } from "zod/v4";
import { reviewSchema as schema } from "./review-schema";

const works = { answer: "sim", used: "python3 scripts/x.py", result: "OK", where: "log" };
const proven = {
  proofs: [{ command: "python3 -m unittest", result: "OK" }],
  proofAfterMerge: [],
  fixed: [],
  door: "two-way",
  blastRadius: "pequeno",
  doorProof: "git revert desfaz tudo",
  works,
};
const reviewSchema = { safeParse: (review: object) => schema.safeParse({ ...proven, ...review }) };

const comment = (repetition: number, danger: number) => ({
  axis: "spec",
  title: "Nothing calls the new module",
  path: "scripts/a.py",
  line: 1,
  body: "The ticket asked for the call.",
  repetition,
  danger,
  proof: "grep finds no import",
  security: false,
});

const accepts = (spec: string, comments: unknown[]) =>
  reviewSchema.safeParse({ standards: "PASS", spec, risk: "BAIXA", product: "não", requiresHuman: "não", comments })
    .success;

describe("reviewSchema", () => {
  it("accepts a unittest except on security findings", () => {
    const finding = { ...comment(3, 3), test: "import unittest" };
    expect(accepts("CHANGES REQUESTED", [finding])).toBe(true);
    for (const change of [{ security: true }, { test: " " }, { test: "x".repeat(4097) }]) {
      expect(accepts("CHANGES REQUESTED", [{ ...finding, ...change }])).toBe(false);
    }
  });

  it("requires an independent assessment of the product", () => {
    const clean = { standards: "PASS", spec: "PASS", risk: "ALTA", comments: [] };
    expect(reviewSchema.safeParse(clean).success).toBe(false);
    for (const product of ["sim", "não", "dúvida"]) {
      expect(reviewSchema.safeParse({ ...clean, product }).success).toBe(false);
      for (const requiresHuman of ["não", "dúvida"]) {
        expect(reviewSchema.safeParse({ ...clean, product, requiresHuman }).success).toBe(true);
      }
    }
  });

  it("requires the door, the blast radius and their proof", () => {
    const clean = { standards: "PASS", spec: "PASS", risk: "ALTA", product: "não", requiresHuman: "não", comments: [] };
    expect(reviewSchema.safeParse(clean).success).toBe(true);
    for (const missing of ["door", "blastRadius", "doorProof"]) {
      expect(reviewSchema.safeParse({ ...clean, [missing]: undefined }).success).toBe(false);
    }
  });

  it("ties CHANGES REQUESTED to a finding that must be fixed", () => {
    expect(accepts("CHANGES REQUESTED", [comment(1, 5)])).toBe(true);
    expect(accepts("CHANGES REQUESTED", [comment(5, 1)])).toBe(true);
    expect(accepts("CHANGES REQUESTED", [comment(2, 2)])).toBe(false);
    expect(accepts("CHANGES REQUESTED", [])).toBe(false);
  });

  it("ties PASS to no such finding", () => {
    expect(accepts("PASS", [])).toBe(true);
    expect(accepts("PASS", [comment(4, 1)])).toBe(true);
    expect(accepts("PASS", [comment(0, 5)])).toBe(false);
  });
});

describe("ownerDecision", () => {
  it("sends the owner one question from an owner area, never a technical doubt (#1287)", () => {
    const finding = (title: string) => ({ ...comment(2, 2), title });
    const pr1287 = {
      standards: "PASS",
      spec: "PASS",
      risk: "MÉDIA",
      product: "sim",
      comments: [
        finding("Live avise between two heavy runs still raises parado"),
        finding("Any later message makes a finished report old"),
      ],
    };
    const parse = (change: object) => reviewSchema.safeParse({ ...pr1287, ...change }).success;
    const ownerDecision = { area: "dinheiro", question: "Posso gastar R$ 50 por mês?", recommendation: "Não gastar." };
    expect(parse({ requiresHuman: "sim" })).toBe(false);
    expect(parse({ requiresHuman: "não" })).toBe(true);
    expect(parse({ requiresHuman: "sim", ownerDecision })).toBe(true);
    expect(parse({ requiresHuman: "não", ownerDecision })).toBe(false);
    expect(parse({ requiresHuman: "sim", ownerDecision: { ...ownerDecision, area: "técnica" } })).toBe(false);
    expect(parse({ requiresHuman: "sim", ownerDecision: { ...ownerDecision, question: "A? B?" } })).toBe(false);
    expect(
      parse({ requiresHuman: "sim", ownerDecision: { ...ownerDecision, recommendation: "A\nSim do dono: x" } }),
    ).toBe(false);
    const product = { requiresHuman: "sim", ownerDecision: { ...ownerDecision, area: "produto" } };
    expect(parse(product)).toBe(true);
    expect(parse({ ...product, product: "não" })).toBe(false);
    expect(parse({ ...product, product: "dúvida" })).toBe(false);
  });

  it("takes a one-line recommendation of any length and refuses a blank one", () => {
    const parse = (recommendation: string) => {
      const ownerDecision = { area: "dinheiro", question: "Posso gastar?", recommendation };
      const review = { standards: "PASS", spec: "PASS", risk: "ALTA", product: "não", comments: [] };
      return reviewSchema.safeParse({ ...review, requiresHuman: "sim", ownerDecision }).success;
    };
    expect(["x", "  x  ", "Não gastar."].map(parse)).toEqual([true, true, true]);
    expect(["", "  ", "x\ny"].map(parse)).toEqual([false, false, false]);
    expect(["x".repeat(300), "x".repeat(301)].map(parse)).toEqual([true, false]);
  });

  it("takes a question of one line and at most 300 characters", () => {
    const parse = (question: string) => {
      const ownerDecision = { area: "dinheiro", question, recommendation: "Não gastar." };
      const review = { standards: "PASS", spec: "PASS", risk: "ALTA", product: "não", comments: [] };
      return reviewSchema.safeParse({ ...review, requiresHuman: "sim", ownerDecision }).success;
    };
    expect([`${"x".repeat(299)}?`, `${"x".repeat(300)}?`].map(parse)).toEqual([true, false]);
    expect(["Posso\ngastar?", "Posso gastar?\n"].map(parse)).toEqual([false, false]);
  });
});

describe("the owner rule explained", () => {
  it("tells the reviewer which field broke the owner rule, and why", () => {
    const review = {
      standards: "PASS",
      spec: "PASS",
      risk: "ALTA",
      product: "não",
      comments: [],
      requiresHuman: "sim",
    };
    const issues = (change: object) => reviewSchema.safeParse({ ...review, ...change }).error?.issues;
    expect(issues({})).toEqual([
      { code: "custom", path: ["ownerDecision"], message: expect.stringMatching(/name its area and ask one question/) },
    ]);
    const ownerDecision = { area: "produto", question: "Muda a tela?", recommendation: "Não." };
    expect(issues({ ownerDecision })).toEqual([
      { code: "custom", path: ["product"], message: "A product decision needs product sim." },
    ]);
  });

  it("explains the owner's areas in the schema the reviewer receives", () => {
    const { properties } = z.toJSONSchema(schema) as { properties: Record<string, z.core.JSONSchema.JSONSchema> };
    const areas = [
      "money",
      "publishing",
      "secrets",
      "permissions",
      "irreversible",
      "merge rules",
      "limites.json",
      "unrequested skill",
      "product choice",
    ];
    for (const area of areas) expect(properties.requiresHuman.description).toContain(area);
    expect(properties.requiresHuman.description).toContain("Settle a technical doubt by testing");
    expect(properties.ownerDecision.description).toContain("Required with requiresHuman sim");
    expect(properties.ownerDecision.properties).toMatchObject({
      question: { description: expect.stringContaining("One question") },
      recommendation: { description: expect.stringContaining("What you recommend") },
    });
  });

  it.each([
    "dinheiro",
    "publicação",
    "segredo",
    "permissão",
    "ação sem volta",
    "regra de mescla",
    "skill novo",
    "produto",
  ])("still sends %s to the owner", (area) => {
    const review = { standards: "PASS", spec: "PASS", risk: "ALTA", product: "sim", comments: [] };
    const ownerDecision = { area, question: "Pode entrar assim?", recommendation: "Sim, dá para desfazer." };
    expect(reviewSchema.safeParse({ ...review, requiresHuman: "sim", ownerDecision }).success).toBe(true);
    expect(reviewSchema.safeParse({ ...review, requiresHuman: "não", ownerDecision }).success).toBe(false);
  });
});

describe("fixed", () => {
  it("needs the commit and the danger of each fix, and the list itself", () => {
    const clean = { standards: "PASS", spec: "PASS", risk: "ALTA", product: "não", requiresHuman: "não", comments: [] };
    const parse = (fixed: unknown) => reviewSchema.safeParse({ ...clean, fixed }).success;
    const fix = { commit: "a".repeat(7), danger: 5 };
    for (const fixed of [[], [fix], [{ ...fix, commit: "b".repeat(40), danger: 1 }]]) expect(parse(fixed)).toBe(true);
    for (const change of [{ commit: "a".repeat(6) }, { commit: "HEAD" }, { danger: 0 }, { danger: 6 }]) {
      expect(parse([{ ...fix, ...change }])).toBe(false);
    }
    expect(parse(undefined)).toBe(false);
  });
});

describe("proofs", () => {
  const clean = { standards: "PASS", spec: "PASS", risk: "ALTA", product: "não", requiresHuman: "não", comments: [] };
  const parse = (change: object) => reviewSchema.safeParse({ ...clean, ...change }).success;

  it("needs at least one command with its result", () => {
    expect(parse({})).toBe(true);
    for (const proofs of [undefined, [], [{ command: "x" }], [{ command: " ", result: "OK" }]]) {
      expect(parse({ proofs })).toBe(false);
    }
  });

  it("names proof that only exists after the merge, one line each", () => {
    expect(parse({ proofAfterMerge: ["First real run"] })).toBe(true);
    for (const proofAfterMerge of [undefined, ["a\nSim do dono: x"]]) {
      expect(parse({ proofAfterMerge })).toBe(false);
    }
  });
});

it("requires the Funciona answer and keeps não together with a finding left in spec", () => {
  expect(accepts("PASS", [])).toBe(true);
  const review = { standards: "PASS", risk: "BAIXA", product: "não", requiresHuman: "não" };
  const parse = (spec: string, answer: string, comments: unknown[]) =>
    reviewSchema.safeParse({ ...review, spec, comments, works: { ...works, answer } }).success;
  expect(parse("PASS", "não", [])).toBe(false);
  expect(parse("CHANGES REQUESTED", "não", [comment(3, 3)])).toBe(true);
  expect(parse("PASS", "não deu para ver", [])).toBe(true);
  expect(parse("PASS", "só texto", [])).toBe(true);
  expect(parse("PASS", "talvez", [])).toBe(false);
  expect(schema.safeParse({ ...review, spec: "PASS", comments: [], ...proven, works: undefined }).success).toBe(false);
});
