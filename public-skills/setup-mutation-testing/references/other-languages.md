# Other languages

## Candidates

Check the tool's current documentation before installing: that it is maintained, its licence, its diff flag and its report format. The flags below are a starting point, not a substitute for `--help`.

| Language | Tool | Limiting to the change |
|---|---|---|
| Go | [Gremlins](https://gremlins.dev) (Apache-2.0, before 1.0) | `gremlins unleash --diff <ref>`, lines |
| Rust | [cargo-mutants](https://mutants.rs) (MIT) | `cargo mutants --in-diff <diff file>`, lines |
| PHP | [Infection](https://infection.github.io) (BSD-3-Clause) | `infection --git-diff-lines --git-diff-base=<ref>`, lines |
| Java, Kotlin | [PIT](https://pitest.org) (Apache-2.0) | pass the changed classes as `targetClasses`, files |
| C# | [Stryker.NET](https://stryker-mutator.io/docs/stryker-net/introduction/) (Apache-2.0) | `--since:<ref>`, files |
| Scala | [Stryker4s](https://stryker-mutator.io/docs/stryker4s/getting-started/) (Apache-2.0) | pass the changed files to `mutate`, files |
| Ruby | [mutant](https://github.com/mbj/mutant) (commercial licence for closed source: ask the user first) | `--since <ref>`, subjects |
| Swift | [muter](https://github.com/muter-mutation-testing/muter) (MIT) | read its docs for a file filter |
| C, C++ | [Mull](https://mull.readthedocs.io) (Apache-2.0) | read its docs for a diff filter |

Installing the tool must not change what the project supports. If adding it to the project manifest raises the minimum language version or changes runtime dependencies, pin it apart (for Go, `go get -modfile=<tool>.mod -tool`).

A diff must include uncommitted and new files. A tool that reads only commits, or ignores untracked files, needs that said in the repo skill (`git add -N` makes a new file visible to `git diff`).

## A language not in the table

Search the language's official documentation and package registry. A tool qualifies when it is maintained, its licence allows this repository's use, it can be limited to changed lines or files, and it says which mutants survived. Try it on a few lines with a weak test before touching the repository.

When none qualifies, tell the user that there is no usable tool, what you looked at and why each failed, and stop. Install nothing and add no line to the instructions file: a check that checks nothing is worse than none.

## Values for the repo skill

Take `{{COMMAND}}`, `{{REPORT_PATH}}`, `{{LIST_COMMAND}}` and `{{STATUS_TABLE}}` from a real report produced by the installed version. Prefer the tool's machine-readable report and write it under `reports/mutation/` when the tool allows it. State in `{{SCOPE}}` whether the limit is lines or files.
