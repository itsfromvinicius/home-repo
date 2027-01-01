import { describe, expect, it } from "vitest";
import { laudoSchema } from "./laudo-schema";

const comum = { causa: "Faltou o arquivo.", prova: "linha 3", proximo: "Crie o arquivo." };
const pessoa = { ...comum, destino: "pessoa", area: "dinheiro", pergunta: "Pago?", recomendacao: "Não." };
const resolvido = { ...comum, destino: "resolvido", commit: "a".repeat(40), teste: "scripts.fabrica.test_x" };
const aceita = (laudo: object) => laudoSchema.safeParse(laudo).success;

describe("laudo", () => {
  it("accepts the four decisions with their own fields", () => {
    const simples = ["retomar", "parar"].map((destino) => ({ ...comum, destino }));
    expect([...simples, pessoa, resolvido].map(aceita)).toEqual([true, true, true, true]);
  });

  it.each(["area", "pergunta", "recomendacao"])("refuses a question to a person without %s", (campo) => {
    expect(aceita({ ...pessoa, [campo]: undefined })).toBe(false);
  });

  it.each(["commit", "teste"])("refuses an already solved issue without %s", (campo) => {
    expect(aceita({ ...resolvido, [campo]: undefined })).toBe(false);
  });

  it("refuses fields of another decision, two questions and tests outside scripts", () => {
    expect(aceita({ ...pessoa, destino: "retomar" })).toBe(false);
    expect(aceita({ ...pessoa, pergunta: "Pago? Quanto?" })).toBe(false);
    expect(aceita({ ...resolvido, teste: "os; rm" })).toBe(false);
  });

  it.each([`x${"a".repeat(8)}`, `${"a".repeat(8)} x`, "a".repeat(7)])("refuses the commit %s", (commit) => {
    expect(aceita({ ...resolvido, commit })).toBe(false);
  });

  it.each(["x scripts.test_x", "scripts.test_x; ls", "scripts"])("refuses the test %s", (teste) => {
    expect(aceita({ ...resolvido, teste })).toBe(false);
  });

  it("names the field that does not fit the decision", () => {
    const { error } = laudoSchema.safeParse({ ...pessoa, area: undefined });
    expect(error?.issues).toMatchObject([
      { code: "custom", path: ["area"], message: "area goes with pessoa, and only with it." },
    ]);
  });
});
