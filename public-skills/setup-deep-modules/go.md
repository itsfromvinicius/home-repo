# Go

The compiler does half of the work:

- **No cycles** between packages: an import cycle does not compile. A cycle between two **modules** can still compile when one side imports a hidden package instead of the entry. `entry-only` catches that import, unless it is a known violation.
- **Entry only**, for anything under an `internal/` folder: only code inside the parent of `internal/` can import it. A module that hides its packages in `billing/internal/` needs no tool for that rule, new modules included.

Two rules are left for [golangci-lint](https://golangci-lint.run), which most repos already run: hidden packages that are **not** under `internal/`, and tests.

## Configure

Merge this into `.golangci.yml` (version 2), with one `entry-only` rule per module that has hidden packages outside `internal/`:

```yaml
version: "2"
linters:
  enable: [depguard, testpackage]
  settings:
    depguard:
      rules:
        entry-only-billing:
          list-mode: lax
          files: ["$all", "!$test", "!**/billing/**"]
          deny:
            - pkg: example.com/shop/billing/
              desc: "entry-only: import example.com/shop/billing"
        tests-through-the-entry:
          list-mode: lax
          files: ["$test"]
          deny:
            - pkg: example.com/shop/billing/
              desc: "tests-through-the-entry: import example.com/shop/billing"
```

- The **trailing slash** in `pkg` matters: it matches the packages below `billing` and leaves `billing` itself free.
- `testpackage` makes a test use `package billing_test`, so it sees only exported names. `depguard` then stops it from importing the packages below, `internal/` ones too.
- `**/billing/**` matches any folder with that name. If two exist, write the longer path.

## Wire

1. The command is `golangci-lint run`. It hides repeated messages, so list today's violations with `--max-same-issues=0 --max-issues-per-linter=0`. If CI already runs it, there is nothing to add; pin the same version locally.
2. For violations that exist today, add one entry per file and import, so the code stays untouched:

   ```yaml
   linters:
     exclusions:
       rules:
         - path: orders/orders\.go
           linters: [depguard]
           text: "'example.com/shop/billing/tax'"
         - path: orders/orders_test\.go
           linters: [testpackage]
   ```

   `text` is what keeps a **new** bad import in that file failing. Keep the inner quotes: without them, `billing/taxes` would pass as well.
3. For a new module, the line you leave says: hidden packages go in `<module>/internal/`, and add the module to `tests-through-the-entry`.

Prove cases 1 and 4 with the enforcer each module has: the compiler for `internal/`, `depguard` for the rest.
