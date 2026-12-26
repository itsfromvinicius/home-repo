# TypeScript and JavaScript

The tool is [dependency-cruiser](https://github.com/sverweij/dependency-cruiser). It reads every import, `import type` included.

## Install

1. Add `dependency-cruiser` as a dev dependency with the repo's package manager.
2. [dependency-cruiser.config.cjs](dependency-cruiser.config.cjs) becomes `.dependency-cruiser.cjs`, next to `package.json`. Where that file exists, keep it and bring in only the rules and options it lacks; name them in your report.
3. Set the four constants at the top. They are regular expressions on paths from the repo root:

| Constant | Meaning | Examples |
|---|---|---|
| `MODULE` | A file inside a module. Its **one** capture group is the module's folder. | `^(src/[^/]+)/`, `^(src/features/[^/]+)/` |
| `ENTRY` | What callers may import. | one file: `^src/[^/]+/index[.][cm]?[jt]sx?$`; every root file: `^src/[^/]+/[^/]+$` |
| `TEST` | Tests and their fixtures. | the default covers `*.test.ts`, `*.spec.ts`, `tests/` and `__tests__/` |
| `SOURCE` | Everything that should be cycle-free. | `^src/` |

## Wire

1. Add the script `boundaries`: `depcruise src`, plus any other folder with code or tests that import modules.
2. Call it from the check, next to the typecheck: `tsc && npm run boundaries && …`.
3. Run it, and read the count at the end. `0 modules` means the tool did not parse the code: `npx depcruise --info` lists the TypeScript versions it supports.
4. If it lists violations, run `npx depcruise-baseline src` with the same folders as the script, and add `--ignore-known` to the script. Commit `.dependency-cruiser-known-violations.json`. With none, leave the flag out.

## What each planted violation fails with

| Plant | Rule name |
|---|---|
| Module A imports a hidden file of B, or of a new module | `entry-only` |
| Code outside every module (`src/main.ts`, `app/`) imports a hidden file | `entry-only-from-outside` |
| A test imports a hidden file, its own module's included | `tests-through-the-entry` |
| Two files or modules import each other | `no-cycles` |

New modules are covered with no change: the rules match paths, not names. Run `boundaries` by itself while planting, so the failure is not from `tsc`.
