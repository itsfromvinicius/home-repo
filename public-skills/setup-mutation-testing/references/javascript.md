# JavaScript and TypeScript: StrykerJS

[StrykerJS](https://stryker-mutator.io/docs/stryker-js/introduction/) (Apache-2.0) takes line ranges, so the command is limited to the changed lines.

## Install

`@stryker-mutator/core` plus the runner that matches the tests:

| Tests run with | Runner package | `testRunner` |
|---|---|---|
| Vitest | `@stryker-mutator/vitest-runner` | `vitest` |
| Jest | `@stryker-mutator/jest-runner` | `jest` |
| Mocha | `@stryker-mutator/mocha-runner` | `mocha` |
| `node:test` or another TAP runner | `@stryker-mutator/tap-runner` | `tap` |
| anything else | none | `command`, with `commandRunner.command` |

Read the runner's page in the documentation before writing `stryker.config.json`. Set `testRunner` and, when a runner package is used, `plugins` with its name (package managers with isolated `node_modules` do not discover it). Add `reports/` and `.stryker-tmp/` to `.gitignore`.

## Command

Copy [../assets/mutate-diff.mjs](../assets/mutate-diff.mjs) into the repository's scripts folder and add `"test:mutation": "node <folder>/mutate-diff.mjs"` to `package.json`. Adjust `SOURCE` and `SKIP` in the copy when the repository keeps tests or generated code elsewhere. Run it from the package folder that holds `package.json`.

It takes `--base <ref>`; on the base branch after a commit, pass `--base HEAD~1`. A mutation that starts inside a changed range and ends outside it is left out. Files whose names contain glob characters, such as `[id].tsx`, are printed as not checked.

## Values for the repo skill

- `{{COMMAND}}`: the package manager's form of `npm run test:mutation`
- `{{SCOPE}}`: `Only lines changed since the base branch are mutated.`
- `{{REPORT_PATH}}`: `reports/mutation/mutation.json`
- `{{LIST_COMMAND}}`:

```bash
jq -r '.files | to_entries[] | .key as $file | .value.mutants[]
  | select(.status == "Survived" or .status == "NoCoverage")
  | "\($file):\(.location.start.line)  \(.status)  \(.mutatorName) -> \(.replacement)"' reports/mutation/mutation.json
```

- `{{STATUS_TABLE}}`:

| Status | Meaning | Act? |
|---|---|---|
| `Survived` | a test ran the changed code and passed | yes |
| `NoCoverage` | no test ran it | yes |
| `Killed`, `Timeout` | the tests caught it | no |
| `CompileError`, `RuntimeError`, `Ignored` | not testable, says nothing about the tests | no |
