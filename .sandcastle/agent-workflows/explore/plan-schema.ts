import { z } from "zod/v4";

const entry = {
  number: z.number().int().describe("The issue this entry is for."),
  duplicate_of: z
    .number()
    .int()
    .optional()
    .describe(
      "Only on a duplicate: the oldest issue in the batch it duplicates. That issue survives. Leave it out when this issue survives. An issue that asks for a step and one that asks for the change itself are never duplicates.",
    ),
  comment: z.string().min(1).describe("The Markdown comment to post on the issue, as-is."),
};

const call = "The call. A duplicate takes the tag of the issue it duplicates.";

export const explorePlanSchema = z
  .strictObject({
    issues: z
      .array(
        z.discriminatedUnion("tag", [
          z.strictObject({
            ...entry,
            tag: z.literal("needs-a-human").describe(call),
            route: z
              .enum(["requested-step", "grill-with-docs", "wayfinder"])
              .describe(
                "What comes next with the owner. requested-step: an explicitly asked for mock, prototype, research, comparison or interview, which authorizes the step and not the product; it wins over the other two. grill-with-docs: small scope, one or a few choices. wayfinder: large scope, or decisions that depend on each other. A duplicate takes the route of the issue it duplicates.",
              ),
          }),
          z.strictObject({ ...entry, tag: z.enum(["easy-call", "blocked"]).describe(call) }),
        ]),
      )
      .describe("One entry per issue in the batch. Every issue exactly once."),
  })
  .superRefine(({ issues }, context) => {
    const verdict = (issue: (typeof issues)[number]) =>
      "route" in issue ? `${issue.tag} / ${issue.route}` : issue.tag;
    issues.forEach((issue, index) => {
      const survivor = issues.find((other) => other.number === issue.duplicate_of);
      if (!survivor || verdict(survivor) === verdict(issue)) return;
      context.addIssue({
        code: "custom",
        path: ["issues", index, "duplicate_of"],
        message: `#${issue.number} (${verdict(issue)}) cannot be a duplicate of #${survivor.number} (${verdict(survivor)}): closing it would lose its verdict. If they ask for different things, such as a step and the change itself, leave duplicate_of out and keep both verdicts.`,
      });
    });
  })
  .describe("The explore plan.");
