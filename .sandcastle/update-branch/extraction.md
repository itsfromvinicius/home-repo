<!-- Source: Matt Pocock, AI Hero course-video-manager, 6d40a1c3. -->

# EMIT STRUCTURED OUTPUT

**Do not make any further changes** — only report what you did. If you could not safely resolve the conflicts, set `refusal` to one line in exactly the form the task gave (``arquivo `path/of/file` barrado pela regra: why``, with the reason in up to 200 characters), and use it as the comment too. Otherwise omit `refusal`. Only for opposite rules that are a product choice, set `question`, every field one line of plain Portuguese (the owner reads it on the phone); omit it in every other case. Name each option by the full rule it keeps, never "A" or "yes": only the chosen option's text reaches the next run, without the question.

Emit a single block as the last thing in your response:

<output>
{
  "question": {
    "pergunta": "Only for a product choice between opposite rules; otherwise omit the whole question field",
    "opcoes": ["recommended choice", "the alternative"],
    "recomendada": "exactly one of opcoes",
    "motivo": "why, in up to 8 words",
    "se_errar": "how to undo it"
  },
  "changes": [{ "file": "path changed, created or deleted outside the conflicting files", "reason": "one line in plain Portuguese" }],
  "comment": "Markdown body posted as a PR comment. Free-form prose. Describe which conflicts existed, how you resolved each, and flag any uncertainty or remaining problems (e.g. typecheck failures, ambiguous intent). Reference commit SHAs or file paths where useful."
}
</output>

The comment is the only safety net for the human author. Write it like you're handing the branch back to them and want them to be able to spot any bad call you made in 30 seconds.
