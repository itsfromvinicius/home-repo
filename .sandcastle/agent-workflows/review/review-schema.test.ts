import { describe, expect, it } from "vitest";
import { reviewSchema } from "./review-schema";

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
      for (const requiresHuman of ["sim", "não", "dúvida"]) {
        expect(reviewSchema.safeParse({ ...clean, product, requiresHuman }).success).toBe(true);
      }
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
