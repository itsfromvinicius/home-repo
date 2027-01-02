import { z } from "zod/v4";
import { ownerAreas } from "../shared/owner-areas";

const result = z.enum(["PASS", "CHANGES REQUESTED"]);

export const mustFix = ({ repetition, danger }: { repetition: number; danger: number }): boolean =>
  repetition * danger >= 5 || danger === 5;

const ownerDecision = z.strictObject({
  area: z.enum(ownerAreas),
  question: z
    .string()
    .regex(/^[^?\n]+\?$/)
    .max(300)
    .describe("One question in plain Portuguese, ending in the only question mark."),
  recommendation: z
    .string()
    .regex(/^[^\n]*\S[^\n]*$/)
    .max(300)
    .describe("What you recommend and why, in Portuguese."),
});

const oneLine = z
  .string()
  .regex(/^[^\n]*\S[^\n]*$/)
  .max(300);

type Owned = { requiresHuman: string; product: string; ownerDecision?: z.infer<typeof ownerDecision> };

const checkOwnerDecision = (review: Owned, context: z.RefinementCtx): void => {
  if ((review.requiresHuman === "sim") !== (review.ownerDecision !== undefined)) {
    context.addIssue({
      code: "custom",
      path: ["ownerDecision"],
      message:
        "requiresHuman sim goes with one ownerDecision: name its area and ask one question. Only a doubt outside every owner area is yours to decide.",
    });
  }
  if (review.ownerDecision?.area === "produto" && review.product !== "sim") {
    context.addIssue({ code: "custom", path: ["product"], message: "A product decision needs product sim." });
  }
};

export const reviewSchema = z
  .strictObject({
    standards: result.describe("The result you wrote in the Standards section of the verdict."),
    spec: result.describe("The result you wrote in the Spec section of the verdict."),
    product: z
      .enum(["sim", "não", "dúvida"])
      .describe("Does the diff change the product or user experience? Judge independently. Use dúvida if unsure."),
    requiresHuman: z
      .enum(["sim", "não", "dúvida"])
      .describe(
        "Choose sim for money, publishing, secrets, permissions, irreversible changes, merge rules, a new exception in excecoes.json, a changed number in limites.json, an unrequested skill or a real product choice; dúvida only if you cannot tell whether the diff touches one of them. Settle a technical doubt by testing.",
      ),
    ownerDecision: ownerDecision
      .optional()
      .describe("Required with requiresHuman sim, absent otherwise. A technical doubt is yours to decide."),
    door: z
      .enum(["two-way", "one-way"])
      .describe("Can this be undone after the merge? Judge from the diff, not the PR body. one-way if unsure."),
    blastRadius: z
      .enum(["pequeno", "grande"])
      .describe(
        "grande when the change can spend money, publish in the owner's name, delete or migrate data with no copy that comes back, or expose or widen access to a secret; also when unsure. Otherwise pequeno.",
      ),
    doorProof: oneLine.describe("In Portuguese: what you ran or read that shows door and blastRadius are right."),
    risk: z
      .enum(["BAIXA", "MÉDIA", "ALTA"])
      .describe("The attention level you saw. ALTA when the change can lose data, spend money, leak or publish."),
    proofs: z
      .array(z.strictObject({ command: oneLine, result: oneLine }))
      .min(1)
      .max(20)
      .describe(
        "The commands you ran yourself on the final commit and what each one showed. Never list what you did not run.",
      ),
    proofAfterMerge: z
      .array(oneLine)
      .max(10)
      .describe(
        "Proof that can only exist after the merge; docs/agents/revisao-de-protegido.md says when it needs the owner. Proof that is missing and possible now is a finding of 5 or more instead. Empty when nothing is missing.",
      ),
    fixed: z
      .array(
        z.strictObject({
          commit: z
            .string()
            .regex(/^[0-9a-f]{7,40}$/)
            .describe("The SHA of a commit you made."),
          danger: z.number().int().min(1).max(5).describe("The highest Danger score among what it fixed, 1 to 5."),
        }),
      )
      .max(50)
      .describe("Every commit you made in this review. Empty when you made none."),
    comments: z
      .array(
        z.strictObject({
          axis: z.enum(["standards", "spec"]).describe("The verdict section the finding belongs to."),
          title: z
            .string()
            .min(1)
            .describe("The finding in a few words, plain text, e.g. 'Server module imports a UI component'."),
          path: z.string().min(1).describe("The file, relative to the repository root."),
          line: z
            .number()
            .int()
            .positive()
            .describe(
              "A line in the file as it is now, inside a hunk of the diff against the base. A comment outside the hunks goes into the verdict instead.",
            ),
          body: z
            .string()
            .min(1)
            .describe(
              "The finding, in Markdown: the rule or spec line it breaks, why it could not be fixed here, and what to do instead.",
            ),
          repetition: z.number().int().min(0).max(5).describe("The Repetition score, 0 to 5."),
          danger: z.number().int().min(1).max(5).describe("The Danger score, 1 to 5."),
          proof: z.string().min(1).describe("One line of proof: how it happened, or the command that shows it."),
          test: z.string().regex(/\S/).max(4096).optional(),
          security: z.boolean().describe("True for a security finding. Its details stay out of the public record."),
        }),
      )
      .describe("One entry per finding you left unfixed, on the first line it concerns. Empty is fine."),
  })
  .superRefine((review, context) => {
    checkOwnerDecision(review, context);
    for (const [index, finding] of review.comments.entries()) {
      if (finding.security && finding.test) {
        context.addIssue({ code: "custom", path: ["comments", index, "test"], message: "No public security test" });
      }
    }
    for (const axis of ["standards", "spec"] as const) {
      const left = review.comments.some((comment) => comment.axis === axis && mustFix(comment));
      if (left !== (review[axis] === "CHANGES REQUESTED")) {
        context.addIssue({
          code: "custom",
          path: [axis],
          message:
            "CHANGES REQUESTED goes with a finding of 5 or more (or danger 5) left in the section, and PASS with none.",
        });
      }
    }
  })
  .describe("The review's results and inline comments.");

export type OwnerDecision = z.infer<typeof ownerDecision>;
export type ReviewComment = z.infer<typeof reviewSchema>["comments"][number];
