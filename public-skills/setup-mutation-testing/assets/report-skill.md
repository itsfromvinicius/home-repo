---
name: mutation-testing
description: Read the mutation report and act on surviving mutants. Use after `{{COMMAND}}`, or when asked whether the tests would notice a broken change.
---

# Mutation testing

`{{COMMAND}}` breaks the changed lines on purpose, one change at a time, and runs the tests against each. {{SCOPE}}

The report is `{{REPORT_PATH}}`, written by the last run. An older file is not the current result: run the command again after any edit.

## Survivors

```bash
{{LIST_COMMAND}}
```

Each line is a change to the source that every test stayed green through.

## Statuses

{{STATUS_TABLE}}

## Acting on a survivor

A survivor is a comment on the test. For each one, do one of two things:

- Write or tighten a test on the behaviour, through the public interface, and run the command again to see the mutant die.
- Say why no behaviour differs (an equivalent mutant, such as `<` to `<=` where both sides give the same result). Write no test for it.

A run with zero mutants verified nothing: say that, not that it passed.

Done when every survivor and every uncovered mutant has a dead mutant or a stated reason. No minimum score applies.
