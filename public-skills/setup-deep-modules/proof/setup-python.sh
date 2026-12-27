#!/usr/bin/env bash
set -euo pipefail
mkdir "$1"
cd "$1"
git init -q -b main
git config user.name demo && git config user.email demo@example.com
mkdir -p clinic/{patients,agenda,reminders} tests .github/workflows
cat > pyproject.toml <<'X'
[project]
name = "clinic"
version = "0.1.0"
requires-python = ">=3.11"

[dependency-groups]
dev = ["pytest", "ruff"]

[tool.pytest.ini_options]
pythonpath = ["."]
X
cat > Makefile <<'X'
check:
	uv run ruff check .
	uv run pytest -q
X
cat > .github/workflows/ci.yml <<'X'
on: push
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v7
      - run: make check
X
printf '.venv\n__pycache__\n.pytest_cache\n.ruff_cache\n' > .gitignore
printf '# Clinic\n\n- Run `make check` before you commit.\n' > CLAUDE.md
touch clinic/__init__.py
cat > clinic/patients/records.py <<'X'
PHONES = {"ada": "555-0100"}


def phone_of(name: str) -> str:
    return PHONES[name.lower()]
X
cat > clinic/patients/__init__.py <<'X'
from clinic.patients.records import phone_of

__all__ = ["phone_of"]
X
cat > clinic/agenda/slots.py <<'X'
def next_slot(taken: list[int]) -> int:
    return next(hour for hour in range(9, 18) if hour not in taken)
X
cat > clinic/agenda/__init__.py <<'X'
from clinic.agenda.slots import next_slot


def book(name: str, taken: list[int]) -> str:
    return f"{name} at {next_slot(taken)}h"
X
cat > clinic/reminders/__init__.py <<'X'
from clinic.agenda import book
from clinic.patients.records import PHONES


def remind(name: str, taken: list[int]) -> str:
    return f"{PHONES[name]}: {book(name, taken)}"
X
cat > tests/test_agenda.py <<'X'
from clinic.agenda.slots import next_slot


def test_skips_taken_hours():
    assert next_slot([9, 10]) == 11
X
cat > tests/test_reminders.py <<'X'
from clinic.reminders import remind


def test_reminds_by_phone():
    assert remind("ada", [9]) == "555-0100: ada at 10h"
X
uv lock -q
make check
git add -A
git commit -qm "Small clinic"
