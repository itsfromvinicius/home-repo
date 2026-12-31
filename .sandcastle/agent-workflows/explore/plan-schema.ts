import { z } from "zod/v4";

const entry = {
  number: z.number().int().positive(),
  duplicate_of: z
    .number()
    .int()
    .positive()
    .optional()
    .describe(
      "Oldest identical idea. An issue that asks for a step and one that asks for the change itself are never duplicates.",
    ),
  comment: z.string().regex(/\S/),
};

const idea = z.discriminatedUnion("tag", [
  z.strictObject({
    ...entry,
    tag: z.literal("needs-a-human"),
    route: z
      .enum(["grill-with-docs", "wayfinder"])
      .describe("Use grill-with-docs for a few choices, wayfinder for large scope or dependent decisions."),
  }),
  z.strictObject({ ...entry, tag: z.literal("easy-call") }),
  z.strictObject({
    ...entry,
    tag: z.literal("blocked"),
    comment: entry.comment.describe("Reason not to pursue the idea."),
  }),
]);

export const explorePlanSchema = z.strictObject({ issues: z.array(idea) }).superRefine(({ issues }, context) => {
  const verdict = (issue: z.infer<typeof idea>) => ("route" in issue ? `${issue.tag} / ${issue.route}` : issue.tag);
  issues.forEach((issue, index) => {
    const survivor = issues.find((other) => other.number === issue.duplicate_of);
    if (!survivor || verdict(survivor) === verdict(issue)) return;
    context.addIssue({
      code: "custom",
      path: ["issues", index, "duplicate_of"],
      message: `#${issue.number} (${verdict(issue)}) cannot be a duplicate of #${survivor.number} (${verdict(survivor)}): leave duplicate_of out and keep both verdicts.`,
    });
  });
});
