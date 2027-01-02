import { z } from "zod/v4";
import stages from "../../../scripts/fabrica/etapas.json" with { type: "json" };
import { explorePlanSchema } from "./plan-schema";
import { researchPlanSchema } from "./research-schema";
import { learning } from "./learning-schema";
import { ownerQuestion } from "../shared/owner-question";

const text = z.string().regex(/\S/);
const number = z.number().int().positive();
const triage = z.strictObject({
  issues: z
    .array(
      z.union([
        z.strictObject({
          number,
          tag: z.literal("easy-call"),
          comment: text.describe("Explain the verified defect and cite path:line in HEAD."),
          reproduction: text,
          observed: text,
        }),
        z.strictObject({
          number,
          tag: z.literal("needs-a-human"),
          route: z.literal("duplicate"),
          original: number,
          comment: text,
        }),
        z.strictObject({
          number,
          tag: z.literal("needs-a-human"),
          route: z.enum(["product-decision", "owner-question"]),
          comment: text,
        }),
        z.strictObject({
          number,
          tag: z.literal("blocked"),
          comment: text.describe("Name the missing information or external blocker."),
        }),
      ]),
    )
    .length(1),
});

const benchmark = z.strictObject({
  issues: z
    .array(
      z.union([
        z.strictObject({
          number,
          resumo: z.string().trim().min(1).max(800),
          protocol: text,
          commands: text,
          data: text,
          result: z.string().regex(/\d/),
          limits: text,
          learning,
        }),
        z.strictObject({ number, tag: z.literal("blocked"), comment: text }),
      ]),
    )
    .length(1),
});

const schemas = {
  benchmark,
  ideia: explorePlanSchema,
  pesquisa: researchPlanSchema,
  triagem: triage,
  prototipo: z.strictObject({
    issues: z
      .array(
        z.strictObject({
          number,
          resumo: z.string().trim().min(1).max(800),
          html: text,
          escolha: ownerQuestion.optional(),
        }),
      )
      .length(1),
  }),
};

export function stageConfig(stage = process.env.ETAPA ?? "agent:explore") {
  const entry = stages[stage as keyof typeof stages];
  const schema = schemas[entry?.formato as keyof typeof schemas];
  if (!schema) throw new Error("Unknown stage");
  return { ...entry, schema };
}
