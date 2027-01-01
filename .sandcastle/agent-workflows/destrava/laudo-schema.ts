import { z } from "zod/v4";
import { ownerAreas } from "../shared/owner-areas";

const text = z.string().regex(/\S/).max(1200);
const needs = { pessoa: ["area", "pergunta", "recomendacao"], resolvido: ["commit", "teste"] } as const;

export const laudoSchema = z
  .strictObject({
    destino: z.enum(["retomar", "resolvido", "pessoa", "parar"]),
    causa: text.describe("Why the run ended without a commit, in plain Portuguese."),
    prova: text.describe("The few words of the log, the file and line, or the commit that show it."),
    proximo: text.describe("What the next run must do differently, or what is missing, in Portuguese."),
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
    area: z.enum(ownerAreas).optional().describe("pessoa only."),
    pergunta: z
      .string()
      .regex(/^[^?\n]+\?$/)
      .max(300)
      .optional()
      .describe("pessoa only: one question in plain Portuguese."),
    recomendacao: text.optional().describe("pessoa only: what you recommend and why."),
  })
  .superRefine((laudo, context) => {
    for (const [destino, fields] of Object.entries(needs)) {
      for (const field of fields) {
        if ((laudo.destino === destino) !== (laudo[field] !== undefined)) {
          context.addIssue({
            code: "custom",
            path: [field],
            message: `${field} goes with ${destino}, and only with it.`,
          });
        }
      }
    }
  });
