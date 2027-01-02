---
name: mutation-testing
description: Mutation testing of the lines you changed in this repo, with `python -m scripts.mutar`. Use before reporting a Python, JS or TS change as done, when asked whether the tests would catch a bug, or when reading a surviving mutant.
---

`python -m scripts.mutar` breaks each changed line in small ways (each break is a **mutant**) and runs the tests that reach that code. A mutant no test notices **survived**: the tests would miss that bug too. A survivor is a verdict on the test, so the fix starts in the test.

## Run

1. Run the tests of what you changed until they pass.
2. `python -m scripts.mutar` (`--base <ref>` to compare with something other than `origin/main`). Uncommitted edits count; a new code file needs `git add -N` first.
3. Paste the score line, or the sentence saying there was no mutable line, in the PR body.

The mutants run on GitHub Actions, never on this machine: the command pushes a throwaway `medida/mutar-*` branch, waits, prints the report and deletes the branch. **The command publishes your uncommitted code on a temporary branch of a public repo.** The commit hooks and the private-conversation check run first on exactly what will be sent; a refusal, or a check that cannot run, sends nothing. Unpushed commits go squashed, without their history.

Inside the factory's implement jobs the machine is already an Actions runner: use the `--aqui` command from the job's prompt, which pushes nothing.

Mutants run in parallel, one process per runner core, each on its own copy of the repo; the Actions log shows the progress. A bigger Python change is split across up to 4 machines (`--maquinas <n>` sets how many), and a missing machine report never passes. Each Python mutant runs only the tests that reach its line; where coverage cannot tell, it runs the whole test files and an `AVISO` names the lines. After 24 min the run stops and prints a `PARCIAL` report that says what did not run and never passes: split the change, or make the linked tests faster. `--prazo <seconds>` and `--processos <n>` lower those two limits.

The file's own tests (`test_<name>` next to it, plus linked tests changed in the diff) are mandatory and run first: if they fail without a mutant, the file is not measured. Any other linked test that fails or is slow without a mutant, or does not fit in its share of the deadline, is left out and the report names it (`de fora`). Read a survivor with that list in mind.

Survivors get a second pass: only they run again, against the tests of the modules that import the file directly. The first pass is unchanged, and the second shares the same deadline: what it cannot finish comes out `PARCIAL`, naming the tests left out.

**Make linked tests independent.** Selection can skip or reorder tests. If a test depends on their order or on state another test leaves behind, it can fail even without the mutation. That failure counts as a false kill. Give each test its own setup and cleanup, then check that it passes on its own and in the suite.

## Read each survivor

One round: fix what the survivors show, run again once, and list what is left in the PR body; a leftover survivor does not hold the merge.

`-` is your line, `+` is the mutant the tests accepted. Ask: **what input makes the two give a different result?**

| You find | Do |
|---|---|
| An input, and the behaviour matters | Add the assertion for that input. Boundary mutants (`<` to `<=`) need the value on the boundary. |
| No test runs the line (Stryker's `NoCoverage`, or the whole function survives) | Write the test that calls it, through the public interface. |
| The mutant shows the line does nothing | Delete the code. |
| No input exists (**equivalent**) | Add an entry to the command's `equivalentes/`, in the JSON list of the measured code, named after its path with `__` for each `/` plus `.json`. |
| A difference exists and you accept the risk | Same file, and the reason says which difference and why it is acceptable. |

An entry copies `arquivo`, `codigo` (the `-` line) and `mutacao` (the `+` line) from the report and gives a `motivo`:

```json
{"arquivo": "scripts/x.py", "codigo": "if n <= 0:", "mutacao": "if n < 1:", "motivo": "n is always an integer"}
```

The old `equivalentes.json` is still read while open PRs carry it: add nothing there. A branch that did moves its new entries to the folder; a repeated entry is refused.

An `AVISO` that an entry matches nothing means the code moved on: update or remove it.

## Other refusals

- **No test imports the changed code**: write that test. The report lists the tests it chose for each file; a test counts when it imports the module, directly or through the modules above it.
- **Tests fail without any mutant**: the run happens on a clean Ubuntu checkout with the freios and video dependencies, so a test that leans on this machine fails there.
- **`NÃO conferi`**: the tool covers no such language. Say so in the PR.
