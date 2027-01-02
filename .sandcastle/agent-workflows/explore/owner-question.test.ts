import { describe, expect, it } from "vitest";
import { ownerQuestion, ownerQuestionBlock } from "../shared/owner-question";

const good = { pergunta: "A -> B?", opcoes: ["A", "B"], recomendada: "B", motivo: "safer", se_errar: "revert" };

describe("owner question", () => {
  it("accepts two or three one-line distinct choices that include the recommended one", () => {
    expect(ownerQuestion.parse(good)).toEqual(good);
    expect(ownerQuestion.safeParse({ ...good, opcoes: ["A", "B", "C"] }).success).toBe(true);
    expect(ownerQuestion.safeParse({ ...good, motivo: "x".repeat(300) }).success).toBe(true);
    expect(ownerQuestion.parse({ ...good, motivo: "  safer  " }).motivo).toBe("safer");
  });

  it("refuses anything the phone cannot show as one question", () => {
    for (const bad of [
      { motivo: " " },
      { motivo: "x".repeat(301) },
      { motivo: "two\nlines" },
      { opcoes: ["B"] },
      { opcoes: ["A", "B", "C", "D"] },
      { opcoes: ["B", "B"] },
      { recomendada: "C" },
      { extra: "x" },
    ]) {
      expect(ownerQuestion.safeParse({ ...good, ...bad }).success).toBe(false);
    }
    expect(ownerQuestion.safeParse({ ...good, recomendada: "C" }).error?.issues[0].message).toBe(
      "opcoes must be distinct and include recomendada",
    );
  });

  it("writes a block the reader can parse, without closing the HTML comment early", () => {
    const block = ownerQuestionBlock(good);
    expect(block).toBe(`<!-- fabrica:decisao\n${JSON.stringify(good).replace(">", "\\u003e")}\n-->`);
    expect(JSON.parse(block.split("\n")[1])).toEqual(good);
  });
});
