import { z } from "zod/v4";
import { ownerAreas } from "../shared/owner-areas";

const reserved = /<!--|@|\/(?:home|Users)\/|https?:\/\/|\b(?:\d{1,3}\.){3}\d{1,3}\b/i;
const isPublic = (value: string): boolean => !reserved.test(value.replaceAll("\\", "/"));

const onlyPublic = "Remove links, @, addresses and paths under /home.";

const text = z.string().regex(/\S/).max(1200).refine(isPublic, onlyPublic);
const destinations = ["check", "regra", "conserto", "caminho", "maior", "dono"] as const;

type Laudo = { destino: string; destinos?: readonly string[] };

const named = (laudo: Laudo) => laudo.destino !== "parar";
const investigated = (laudo: Laudo) => laudo.destino === "investigado";

const goesWith = {
  commit: (laudo: Laudo) => laudo.destino === "resolvido",
  teste: (laudo: Laudo) => laudo.destino === "resolvido",
  pr: (laudo: Laudo) => laudo.destino === "esperar",
  area: (laudo: Laudo) => asks(laudo),
  pergunta: (laudo: Laudo) => asks(laudo),
  recomendacao: (laudo: Laudo) => asks(laudo),
  destinos: named,
  titulo: named,
  comando: investigated,
  trecho: investigated,
  chave: named,
  depende: (laudo: Laudo) => laudo.destino === "retomar",
  tamanho: (laudo: Laudo) => laudo.destinos?.includes("maior") ?? false,
} as const;

const asks = (laudo: Laudo): boolean => laudo.destino === "pessoa" || (laudo.destinos?.includes("dono") ?? false);

export const laudoSchema = z
  .strictObject({
    destino: z.enum(["retomar", "esperar", "resolvido", "pessoa", "parar", "investigado"]),
    causa: text.describe("Why the run failed or ended without a commit, in plain Portuguese."),
    prova: text.describe("The log line, file and line, or commit that show it. With parar, what you tried."),
    proximo: text.describe("What must be done differently, or the proposed fix and its test, in Portuguese."),
    prevencao: text.describe("How to keep this from happening again, in Portuguese."),
    commit: z
      .string()
      .regex(/^[0-9a-f]{8,40}$/)
      .optional()
      .describe("resolvido only: the commit on the default branch."),
    teste: z
      .string()
      .regex(/^scripts(\.[A-Za-z0-9_]+)+$/)
      .optional()
      .describe("resolvido only: the unittest module on the default branch that proves it."),
    pr: z
      .string()
      .regex(/^[1-9][0-9]{0,6}$/)
      .optional()
      .describe("esperar only: the number of the open pull request that has the missing code."),
    area: z.enum(ownerAreas).optional().describe("pessoa, or investigado with dono."),
    pergunta: z
      .string()
      .regex(/^[^?\n]+\?$/)
      .max(300)
      .refine(isPublic, onlyPublic)
      .optional()
      .describe("pessoa, or investigado with dono: one question in plain Portuguese."),
    recomendacao: text.optional().describe("pessoa, or investigado with dono: what you recommend and why."),
    destinos: z
      .array(z.enum(destinations))
      .refine((list) => list.some((item) => item !== "dono"), "Use pessoa when only the owner can act.")
      .optional()
      .describe("Every destino but parar: where the prevention goes."),
    titulo: z
      .string()
      .regex(/^[^\n]*\S[^\n]*$/)
      .max(100)
      .refine(isPublic, onlyPublic)
      .optional()
      .describe("Every destino but parar: the title of the prevention issue, in Portuguese."),
    comando: text.optional().describe("investigado only: the one command that reproduces the failure."),
    trecho: text.optional().describe("investigado only: the few log lines of the failure, without private data."),
    chave: z
      .string()
      .regex(/^[a-z0-9-]{3,80}$/)
      .optional()
      .describe("Every destino but parar: short name of the root cause; reuse an existing one when it is the same."),
    depende: z.enum(["sim", "nao"]).optional().describe("retomar only: whether the next run waits for the prevention."),
    tamanho: text.optional().describe("investigado with maior only: how big the problem is."),
  })
  .superRefine((laudo, context) => {
    const onlyInvestigation = laudo.destinos?.some((item) => item === "maior" || item === "dono");
    if (!investigated(laudo) && onlyInvestigation) {
      context.addIssue({ code: "custom", path: ["destinos"], message: "maior and dono are investigado only." });
    }
    for (const [field, applies] of Object.entries(goesWith)) {
      if (applies(laudo) !== (laudo[field as keyof typeof goesWith] !== undefined)) {
        context.addIssue({
          code: "custom",
          path: [field],
          message: `${field} does not fit destino ${laudo.destino} and its destinos.`,
        });
      }
    }
  });
