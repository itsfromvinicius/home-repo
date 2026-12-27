# Python: cosmic-ray

[cosmic-ray](https://cosmic-ray.readthedocs.io/) (MIT) mutates module-level code too. [mutmut](https://mutmut.readthedocs.io/) is faster but skips code outside functions, so a changed constant or table goes unchecked. Keep mutmut if the repository already uses it, and record that gap in the repo skill.

## Install

`cosmic-ray` as a development dependency, in the same environment the tests run in.

## Command

Copy [../assets/mutate_diff.py](../assets/mutate_diff.py) into the repository's scripts folder. Set `TEST_COMMAND` in the copy to the repository's test command, starting with `python` and stopping at the first failure; adjust `SKIP` to where tests and generated code live. Expose it the way the repository exposes tasks, run with the project environment's Python. Add `reports/` to `.gitignore`.

It takes `--base <ref>`. It mutates a temporary copy of the tracked and new files, so the working tree is never edited. The copy and its `src/` come first on `PYTHONPATH`; with another layout, confirm in step 5 that a mutant dies, since tests importing the installed original would let every mutant survive.

## Values for the repo skill

- `{{COMMAND}}`: the command you exposed
- `{{SCOPE}}`: `Only lines changed since the base branch are mutated, in a temporary copy.`
- `{{REPORT_PATH}}`: `reports/mutation/mutation.json`
- `{{LIST_COMMAND}}`:

```bash
jq -r '.[] | select(.status == "survived") | "\(.file):\(.line)  \(.operator)\n\(.diff)"' reports/mutation/mutation.json
```

- `{{STATUS_TABLE}}`:

| Status | Meaning | Act? |
|---|---|---|
| `survived` | the tests passed with the change | yes; no coverage also shows up here |
| `killed` | a test failed or timed out | no |
| `incompetent` | the change could not run | no |
| `not_run` | the run stopped early | run again |
