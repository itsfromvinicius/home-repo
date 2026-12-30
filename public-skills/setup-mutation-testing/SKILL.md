---
disable-model-invocation: true
name: setup-mutation-testing
description: Set up mutation testing in a repository of any language, scoped to the lines of the current diff, with a repo skill for reading the report.
---

# Setup mutation testing

A mutation tool breaks the code on purpose and checks that a test fails. Set it up so that one command checks only what the current change touched, and so that the next agent knows how to read the result.

The result is information about the tests. Leave it out of hooks, CI gates and score thresholds unless the user asks for one.

## 1. Detect

Find, from the manifests and lock files, per folder in a monorepo: each language, the package manager, the test runner and the test command. Note the agent instructions file (`AGENTS.md` or `CLAUDE.md`), the skills folder (`.agents/skills/` or `.claude/skills/`) and any mutation tool already configured.

Run the test command. Mutation results mean nothing on a suite that fails or does not exist: in that case report it and stop.

Done when the test command has passed and each language has its runner named.

## 2. Pick and install the tool

Read the one reference that matches the language:

- JavaScript or TypeScript: [references/javascript.md](references/javascript.md)
- Python: [references/python.md](references/python.md)
- anything else, including a language no table lists: [references/other-languages.md](references/other-languages.md)

Keep a tool the repository already uses. Install as a development dependency with the repository's package manager.

Done when the installed tool runs in this repository and prints its version.

## 3. One command

Give the repository a single command that mutates only the lines changed since the base branch, uncommitted and new files included, the way the reference shows. Name it as the repository names its tasks (`test:mutation` in `package.json`, a `Makefile` target, a script).

A tool that cannot take lines gets limited to the changed files. Say so to the user and in the repo skill.

Done when the command, run with no source change, says there is nothing to mutate and exits 0.

## 4. Write the repo skill

Fill in a copy of [assets/report-skill.md](assets/report-skill.md) for `<skills folder>/mutation-testing/SKILL.md`: replace every `{{...}}` with this tool's real command, paths and statuses, taken from the reference and checked against a real report. Without a skills folder, use `.claude/skills/` for a repository with `CLAUDE.md` and `.agents/skills/` otherwise.

If a `mutation-testing` skill already exists there, leave it untouched, show the user the difference between it and the filled-in copy, and ask before replacing it. Without a yes, keep theirs and say so in the report.

Done when no `{{` is left in the new skill and an existing one was replaced only with the user's yes.

## 5. Prove it catches a weak test

In a temporary source file and test file, inside the folders the tool already covers:

1. Write a function with a boundary, such as free shipping from 50, and a test that avoids the boundary.
2. Run the command: at least one mutant survives. Find it using only the repo skill.
3. Add the boundary assertion and run again: that mutant is killed.
4. Delete both temporary files and the proof report.

If step 2 reports no survivor or no mutant, the setup is not working: fix it before going on.

Done when you saw the same mutant survive and then die, and `git status` shows only setup changes.

## 6. Add the check

Under `## Verification checks` in `AGENTS.md` or `CLAUDE.md`, add the command as the last item of the numbered list, after the tests. Create the section if it is missing; with neither file, create `AGENTS.md`. Add this sentence below the list: `Survivors are comments on the tests, not a gate: follow the mutation-testing skill.`

Done when the command appears exactly once.

## Report

Tell the user the tool, the command, the files changed, the mutant that survived and then died, and what stays unchecked: files the command skips, a diff limited by file, a language with no usable tool.
