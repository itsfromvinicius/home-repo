import { z } from "zod/v4";
import { learning } from "./learning-schema";

export const researchPlanSchema = z.strictObject({
  issues: z
    .array(
      z.strictObject({
        number: z.number().int().positive(),
        resumo: z.string().trim().min(1).max(800),
        texto: z.string().regex(/\S/),
        learning,
      }),
    )
    .length(1),
});
