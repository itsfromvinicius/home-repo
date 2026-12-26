---
name: setup-deep-modules
description: Set up deep modules in your repo, whatever its language. Finds your stack, installs the import checker that fits it, and makes your checks fail on any import that skips a module's entry.
disable-model-invocation: true
---

# Setup Deep Modules

A **deep module** does much and asks little of the code that calls it. Callers import its **entry**; every other file in it is **hidden**, so it can change without breaking them.

This skill makes the repo's own check enforce four rules:

1. **Entry only**: code outside a module imports its entry.
2. **Free inside**: files of one module import each other freely, short of a cycle.
3. **Tests through the entry**: a test reaches modules the way callers do, its own module included.
4. **No cycles**, between modules or between files of one module.

It changes setup files only. The repo's code stays as it is, and imports that break a rule today are recorded as known violations.

## 1. Read the repo

Find out:

- **Languages**, from the manifests. In a repo with several, map each folder to its language and run steps 2 to 5 once per language.
- **Package manager**, from the lockfile, and **test runner**.
- **The check**: the one command people and CI already run before merging.
- **Modules**: the folders whose direct children are one topic each. Keep the layout the repo has.
- **Entries**: what callers outside a module import today: one named file, every file at the module's root, or the package itself.
- **Rules already there**: the compiler's own visibility, an import rule in a linter, a line in the agent instructions.

If the layout supports two readings of modules or entries, ask the user which one holds before you install.

**Done when** each item has an answer with the file that shows it.

## 2. Choose the tool

| Language | Read |
|---|---|
| TypeScript, JavaScript | [typescript.md](typescript.md) |
| Python | [python.md](python.md) |
| Go | [go.md](go.md) |
| Any other | [other-languages.md](other-languages.md) |

What the compiler already guarantees needs no tool. If the repo already runs a tool that can enforce the rules left over, extend that one instead of adding another.

**Done when** each of the four rules has a named enforcer, or is written down as **not enforced** with the reason.

## 3. Install and configure

Install the tool with the repo's package manager, pinned where the repo declares its other tools, so a fresh clone and CI get it too. Then write the rules for the modules and entries from step 1. Name each rule after the ones above, so a failure says what broke.

**Done when** the tool runs, reports more than zero files read, and every violation it lists is a real one in the code.

## 4. Wire it into the check

Add the rules to the check from step 1, so people and CI run them without a new habit. Record today's violations in the tool's list of known violations, each as one file and one import: the check is green now and fails on every new one, in those same files too.

If the repo has a commit hook, time the rules' command. At about 2 seconds or less, add it to the hook too, to run only when a commit changes code in that language; slower, leave it in the check and report the time. If there is no hook, only offer one in the report.

**Done when** the check runs the rules and passes, and the hook question has its answer: added, too slow with the time, or offered.

## 5. Prove it

A rule that never failed proves nothing. Plant each of these, one at a time:

1. In module A, import a hidden file of module B.
2. In a test of module A, import a hidden file of A.
3. Make two modules import each other.
4. Create a new module and import its hidden file from A.

For each: run the rules and see them **pass**, plant it and see it **fail with that rule's name**, take it out and see them **pass**. Plant code that compiles, so the failure comes from the rule. Where the compiler is the enforcer, its error is the proof.

If a planted violation passes, fix the rules and prove again. If the tool cannot catch it, tell the user which rule is **not enforced**. Case 4 passes when rules are written per module: then the line in step 6 must say what to do for a new module.

**Done when** every case was seen to pass, fail and pass, or is reported as not enforced, and `git status` shows only the setup.

## 6. Leave one line

Add one line to `CLAUDE.md`, or to `AGENTS.md` if that is the file the repo uses; create `AGENTS.md` if there is neither. Say where modules live, what the entry is, the command that checks it, and what a new module needs if anything. For example:

> Modules live in `src/<name>/`. Import one only through its `index.ts`, tests included: `npm run boundaries`.

**Done when** the line is there. Then report what was installed and why that tool, the pass, fail, pass output, each known violation with its file and rule, and every rule that is not enforced.
