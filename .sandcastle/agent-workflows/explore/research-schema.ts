import { z } from "zod/v4";
import { result } from "./plan-schema";

export const researchPlanSchema = z.strictObject({
  issues: z
    .array(
      z.strictObject({
        number: z.number().int().positive(),
        tag: z.literal("step"),
        route: z.literal("requested-step"),
        kind: z.literal("research"),
        comment: z.string().trim().min(1).max(800),
        material: result.omit({ html: true }),
      }),
    )
    .length(1),
});
