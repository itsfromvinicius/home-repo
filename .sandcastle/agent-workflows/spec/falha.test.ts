import { StructuredOutputError } from "@ai-hero/sandcastle";
import { describe, expect, it } from "vitest";
import { cota, codigo } from "./falha";

describe("redação da spec", () => {
  it("distingue a recusa da API de texto produzido pelo modelo", () => {
    expect(cota('{"type":"assistant","error":"rate_limit"}')).toBe(true);
    expect(cota('{"type":"rate_limit_event","rate_limit_info":{"status":"rejected"}}')).toBe(true);
    for (const linha of [
      '{"type":"assistant","message":"rate_limit"}',
      '{"type":"rate_limit_event","rate_limit_info":{"status":"allowed"}}',
      "quota exceeded",
      "null",
    ]) {
      expect(cota(linha)).toBe(false);
    }
  });

  it("não transporta o diagnóstico livre", () => {
    expect(codigo(true, new Error("privado"))).toBe(41);
    expect(codigo(false, new Error("privado"))).toBe(44);
    const erro = new StructuredOutputError("inválido", {
      tag: "spec",
      rawMatched: "privado",
      branch: "teste",
      commits: [],
    });
    expect(codigo(false, erro)).toBe(43);
    expect(codigo(true, erro)).toBe(41);
  });
});
