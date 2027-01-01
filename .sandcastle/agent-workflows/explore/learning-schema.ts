import { z } from "zod/v4";

const line = z.string().regex(/^.*\S.*$/);

export const learning = z.discriminatedUnion("kind", [
  z.strictObject({ kind: z.literal("none") }),
  z.strictObject({ kind: z.literal("technical"), change: line }),
  z.strictObject({ kind: z.literal("product"), question: line }),
]);
