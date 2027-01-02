import { describe, expect, it } from "vitest";
import { laudoSchema } from "./laudo-schema";

const comum = { causa: "Faltou o arquivo.", prova: "linha 3", proximo: "Crie o arquivo.", prevencao: "Nomear." };
const causa = { chave: "falta-arquivo", titulo: "Nomear o arquivo", destinos: ["regra"] };
const nomeado = { ...comum, ...causa };
const pessoa = { ...nomeado, destino: "pessoa", area: "dinheiro", pergunta: "Pago?", recomendacao: "Não." };
const resolvido = { ...nomeado, destino: "resolvido", commit: "a".repeat(40), teste: "scripts.fabrica.test_x" };
const retomar = { ...nomeado, destino: "retomar", depende: "nao" };
const aceita = (laudo: object) => laudoSchema.safeParse(laudo).success;

describe("laudo", () => {
  it("accepts the four decisions with their own fields", () => {
    const parar = { ...comum, destino: "parar" };
    expect([retomar, parar, pessoa, resolvido].map(aceita)).toEqual([true, true, true, true]);
  });

  const feito = {
    ...comum,
    destino: "investigado",
    destinos: ["conserto", "check"],
    titulo: "Ler a chave",
    comando: "python -m unittest scripts.fabrica.test_x",
    trecho: "KeyError",
    chave: "chave-ausente",
  };
  const dono = { area: "dinheiro", pergunta: "Pago?", recomendacao: "Não." };

  it("accepts an investigation with one or more destinations", () => {
    const maior = { ...feito, destinos: ["maior"], tamanho: "Dois dias." };
    const comDono = { ...feito, ...dono, destinos: ["conserto", "dono"] };
    expect([feito, maior, comDono].map(aceita)).toEqual([true, true, true]);
  });

  it.each(["x", " x", "x ", "Ler a chave "])("accepts the one-line title %j", (titulo) => {
    expect(aceita({ ...feito, titulo })).toBe(true);
  });

  it.each([
    { chave: "X-chave" },
    { chave: "chave-X" },
    { titulo: "\nb" },
    { titulo: "a\n" },
    { destinos: [] },
    { destinos: ["dono"], ...dono },
    { destinos: ["outro"] },
    { destinos: ["maior"] },
    { destinos: ["conserto", "dono"] },
    { tamanho: "Grande." },
    { comando: undefined },
    { chave: "Com Espaço" },
    { titulo: "a\nb" },
  ])("refuses the investigation with %o", (mudanca) => {
    expect(aceita({ ...feito, ...mudanca })).toBe(false);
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
      { code: "custom", path: ["area"], message: "area does not fit destino pessoa and its destinos." },
    ]);
  });
});

describe("retry", () => {
  it.each([
    { prevencao: undefined },
    { chave: undefined },
    { depende: undefined },
    { depende: "talvez" },
    { destinos: ["maior"], tamanho: "Grande." },
    { destinos: ["regra", "dono"], area: "dinheiro", pergunta: "Pago?", recomendacao: "Não." },
    { comando: "x" },
  ])("refuses the retry with %o", (mudanca) => {
    expect(aceita({ ...retomar, ...mudanca })).toBe(false);
  });
});

describe("wait for another pull request", () => {
  const esperar = { ...nomeado, destino: "esperar", pr: "12" };

  it("accepts the number of the pull request", () => {
    expect(aceita(esperar)).toBe(true);
  });

  it.each([{ pr: undefined }, { pr: "0" }, { pr: "#12" }, { pr: "12 x" }, { depende: "nao" }, { destino: "parar" }])(
    "refuses the wait with %o",
    (mudanca) => {
      expect(aceita({ ...esperar, ...mudanca })).toBe(false);
    },
  );
});

describe("published text", () => {
  const comTrecho = (prova: string) => aceita({ ...comum, destino: "parar", prova });
  const endereco = [10, 0, 0, 1].join(".");

  it.each(["/home/runner/x.py", "C:\\Users\\$USER", "https://a.b", "@x", endereco, "<!-- x"])(
    "refuses %j, which the apply job would drop",
    (trecho) => {
      expect(comTrecho(`KeyError ${trecho}`)).toBe(false);
    },
  );

  it("refuses the same text in the title and in the question", () => {
    const investigado = { ...comum, destino: "investigado", destinos: ["conserto"], comando: "x", trecho: "x" };
    const comTitulo = (titulo: string) => aceita({ ...investigado, chave: "chave-x", titulo });
    const comPergunta = (pergunta: string) => aceita({ ...pessoa, pergunta });
    expect([comTitulo("Ler x"), comTitulo("Ler @x")]).toEqual([true, false]);
    expect([comPergunta("Pago x?"), comPergunta("Pago @x?")]).toEqual([true, false]);
  });

  it.each(["scripts/fabrica/x.py", "home/x", "Python 3.12.1"])("accepts %j", (trecho) => {
    expect(comTrecho(trecho)).toBe(true);
  });
});
