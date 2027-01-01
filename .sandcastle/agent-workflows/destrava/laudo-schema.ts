import { z } from "zod/v4";
import { ownerAreas } from "../shared/owner-areas";

const reserved = /<!--|@|\/(?:home|Users)\/|https?:\/\/|\b(?:\d{1,3}\.){3}\d{1,3}\b/i;
const isPublic = (value: string): boolean => !reserved.test(value.replaceAll("\\", "/"));

const onlyPublic = "Remove links, @, addresses and paths under /home.";

const text = z.string().regex(/\S/).max(1200).refine(isPublic, onlyPublic);
const destinations = ["check", "regra", "conserto", "caminho", "maior", "dono"] as const;

type Laudo = { destino: string; destinos?: readonly string[] };

const goesWith = {
  commit: (laudo: Laudo) => laudo.destino === "resolvido",
  teste: (laudo: Laudo) => laudo.destino === "resolvido",
  area: (laudo: Laudo) => asks(laudo),
  pergunta: (laudo: Laudo) => asks(laudo),
  recomendacao: (laudo: Laudo) => asks(laudo),
  destinos: (laudo: Laudo) => laudo.destino === "investigado",
  titulo: (laudo: Laudo) => laudo.destino === "investigado",
  comando: (laudo: Laudo) => laudo.destino === "investigado",
  trecho: (laudo: Laudo) => laudo.destino === "investigado",
  chave: (laudo: Laudo) => laudo.destino === "investigado",
  tamanho: (laudo: Laudo) => laudo.destinos?.includes("maior") ?? false,
} as const;

const asks = (laudo: Laudo): boolean => laudo.destino === "pessoa" || (laudo.destinos?.includes("dono") ?? false);

export const laudoSchema = z
  .strictObject({
    destino: z.enum(["retomar", "resolvido", "pessoa", "parar", "investigado"]),
    causa: text.describe("Why the run failed or ended without a commit, in plain Portuguese."),
    prova: text.describe("The log line, file and line, or commit that show it. With parar, what you tried."),
    proximo: text.describe("What must be done differently, or the proposed fix and its test, in Portuguese."),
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
      .describe("investigado only: one or more destinations."),
    titulo: z
      .string()
      .regex(/^[^\n]*\S[^\n]*$/)
      .max(100)
      .refine(isPublic, onlyPublic)
      .optional()
      .describe("investigado only: the title of the new issue, in Portuguese."),
    comando: text.optional().describe("investigado only: the one command that reproduces the failure."),
    trecho: text.optional().describe("investigado only: the few log lines of the failure, without private data."),
    chave: z
      .string()
      .regex(/^[a-z0-9-]{3,80}$/)
      .optional()
      .describe("investigado only: short name of the root cause; reuse the one in consertos.md when it is the same."),
    tamanho: text.optional().describe("investigado with maior only: how big the problem is."),
  })
  .superRefine((laudo, context) => {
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
