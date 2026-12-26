# Other languages

These are candidates read from their official docs, not setups proven by this skill. Read the current docs before you install.

| Language | Start from | Today's violations | Watch for |
|---|---|---|---|
| Java, Kotlin | [ArchUnit](https://www.archunit.org): rules run as ordinary tests; `slices().should().beFreeOfCycles()` | wrap each rule in `FreezingArchRule.freeze(...)` | It reads compiled classes, so import test classes too for rule 3 |
| C# | One project per module and `internal`, then [ArchUnitNET](https://github.com/TNG/ArchUnitNET) for namespaces inside a project | see its docs | Projects cannot reference each other in a cycle; namespaces can |
| PHP | [Deptrac](https://github.com/deptrac/deptrac): layers and a ruleset | `--formatter=baseline` writes the file to import | No cycle rule found in its docs |
| Ruby | [Packwerk](https://github.com/Shopify/packwerk), plus [packwerk-extensions](https://github.com/rubyatscale/packwerk-extensions) for `enforce_privacy` | `packwerk update-todo` | It needs Zeitwerk-style autoloading, as in Rails |
| Rust | The compiler: items are private unless `pub`, crates cannot form a cycle, and `tests/` sees only `pub` | nothing records them: name each one in your report | Modules inside one crate can form a cycle, and `#[cfg(test)]` inside a file sees private items |

## Choosing one

Look first for what the compiler or the build tool guarantees, then for a dedicated tool in its **official docs and repository**. Accept a tool only when all of these hold:

- it can say "only this path may be imported from outside", not just "layer X may use layer Y"
- it had a release or a fix in the last year
- its licence allows use in this repo
- it exits with an error code, so a check can fail
- the repo can declare it: a package manager, a tool file or a CI step that already exists installs it. Otherwise the check breaks for everyone who does not have it

Then prove it **before** touching the user's repo: in a temporary folder, make two tiny modules, plant a hidden import, and see the tool fail on it.

If nothing passes, **stop and tell the user**: what you looked at, why each fell short, and that the repo has no protection yet. Leave the repo as you found it. A grep script written on the spot is not a substitute unless the user asks for one.
