# Python

The tool is [import-linter](https://github.com/import-linter/import-linter). It builds the import graph and checks **contracts** against it. It needs Python 3.11 or newer.

## Install

Add `import-linter` to the dev dependencies with the repo's package manager. Put the contracts where the repo keeps its tool settings: `pyproject.toml`, or a `.importlinter` file (INI).

For a package `shop` with the modules `shop.billing` and `shop.customers`, each with its `__init__.py` as entry, and tests in `tests/`:

```toml
[tool.importlinter]
root_packages = ["shop", "tests"]

[[tool.importlinter.contracts]]
name = "entry-only: billing"
type = "protected"
protected_modules = ["shop.billing.*"]
allowed_importers = ["shop.billing"]

[[tool.importlinter.contracts]]
name = "entry-only: customers"
type = "protected"
protected_modules = ["shop.customers.*"]
allowed_importers = ["shop.customers"]

[[tool.importlinter.contracts]]
name = "entry-only: new modules"
type = "private_modules"

[[tool.importlinter.contracts]]
name = "no-cycles"
type = "acyclic_siblings"
ancestors = ["shop"]
```

- `acyclic_siblings` with no `depth` checks every level, so a cycle between two files of one module fails too. It compares siblings only: a hidden file that imports its own `__init__.py` passes. Report that one case as not enforced, with no extra contract for it.
- One `protected` contract **per module that has hidden files**. A module's own files are allowed, because the allowed importer includes everything below it.
- `private_modules` covers files named with a leading underscore in any module, listed or not. That is how a **new module** is protected without touching the contracts: name its hidden files `_store.py`. Say so in the line you leave.
- `root_packages` lists `tests` so that tests obey the entry too. Tests are only in the graph if their folder is importable.
- If tests live **inside** a module, the `protected` contract lets them through. Give that folder an `__init__.py`, or the tests are not read at all, and add per module:

  ```toml
  [[tool.importlinter.contracts]]
  name = "tests-through-the-entry: billing"
  type = "forbidden"
  source_modules = ["shop.billing.tests"]
  forbidden_modules = ["shop.billing.tax"]
  allow_indirect_imports = true
  ```

  List every hidden file. Without `allow_indirect_imports`, a correct test fails too, because the entry it uses imports the hidden file.

## Wire

1. The command is `lint-imports`. Run it from the repo root; if `tests` is not found, run `PYTHONPATH=. lint-imports`. Read `Analyzed N files` and compare N with the files you expect.
2. Add it to the check, next to the linter or the tests.
3. For violations that exist today, add `ignored_imports = ["shop.orders.receipt -> shop.customers.store"]` to the contract that breaks. It fails again when that import is gone, which is the reminder to delete the line.
