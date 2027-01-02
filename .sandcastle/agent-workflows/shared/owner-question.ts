import { z } from "zod/v4";

const line = z
  .string()
  .trim()
  .min(1)
  .max(300)
  .regex(/^[^\n]*$/);

export const ownerQuestion = z
  .strictObject({
    pergunta: line,
    opcoes: z.array(line).min(2).max(3),
    recomendada: line,
    motivo: line,
    se_errar: line,
  })
  .refine((q) => new Set(q.opcoes).size === q.opcoes.length && q.opcoes.includes(q.recomendada), {
    message: "opcoes must be distinct and include recomendada",
  });

export type OwnerQuestion = z.infer<typeof ownerQuestion>;

export function ownerQuestionBlock(question: OwnerQuestion): string {
  return `<!-- fabrica:decisao\n${JSON.stringify(question).replaceAll(">", "\\u003e")}\n-->`;
}
