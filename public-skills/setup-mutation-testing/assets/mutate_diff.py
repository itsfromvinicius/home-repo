#!/usr/bin/env python3
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from cosmic_ray.work_db import WorkDB, use_db
from cosmic_ray.work_item import WorkerOutcome, WorkResult

TEST_COMMAND = "python -m pytest -x -q"
SKIP = re.compile(
    r"(^|/)(\.claude|\.agents|tests?|docs|migrations|\.venv|venv|build|dist)/|(^|/)(test_[^/]*|[^/]*_test|conftest|setup)\.py$"
)
REPORT = Path("reports/mutation/mutation.json")
HUNK = re.compile(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@")


def git(*args):
    command = ["git", "-c", "core.quotepath=off", *args]
    return subprocess.run(command, capture_output=True, check=True, text=True, errors="replace").stdout


def base_ref():
    if "--base" in sys.argv:
        return sys.argv[sys.argv.index("--base") + 1]
    for ref in ("origin/HEAD", "origin/main", "origin/master", "main", "master"):
        if subprocess.run(["git", "rev-parse", "--verify", "--quiet", ref], capture_output=True).returncode == 0:
            return ref
    return "HEAD"


def listed(*args):
    return [name for name in git("ls-files", "-z", *args).split("\0") if name]


def is_source(name):
    own = os.path.realpath(name) == os.path.realpath(__file__)
    return name.endswith(".py") and not SKIP.search(name) and not own


def changed_lines(base):
    options = (
        "-U0",
        "--relative",
        "--no-ext-diff",
        "--no-color",
        "--diff-filter=d",
        "--src-prefix=a/",
        "--dst-prefix=b/",
    )
    changed, name, in_header = {}, None, False
    for line in git("diff", *options, base, "--").split("\n"):
        if line.startswith("diff --git "):
            name, in_header = None, True
        elif in_header and line.startswith("+++ b/"):
            name = line[6:].rstrip("\t")
        hunk = HUNK.match(line)
        if hunk:
            in_header = False
            start, count = int(hunk[1]), int(hunk[2] or 1)
            if name and count:
                changed.setdefault(name, set()).update(range(start, start + count))
    for untracked in listed("--others", "--exclude-standard"):
        if is_source(untracked) and Path(untracked).is_file():
            changed[untracked] = set(range(1, len(Path(untracked).read_bytes().splitlines()) + 1))
    return {name: lines for name, lines in changed.items() if lines and is_source(name)}


def copy_project(target):
    for name in listed("--cached", "--others", "--exclude-standard"):
        if Path(name).is_file():
            destination = target / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(name, destination)


def environment(copy):
    paths = [str(copy), str(copy / "src"), os.environ.get("PYTHONPATH", "")]
    return {
        **os.environ,
        "PYTHONPATH": os.pathsep.join(filter(None, paths)),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PATH": os.pathsep.join([str(Path(sys.executable).parent), os.environ.get("PATH", "")]),
    }


def cosmic(copy, *args):
    subprocess.run([sys.executable, "-m", "cosmic_ray.cli", *args], cwd=copy, env=environment(copy), check=True)


def baseline_seconds(copy):
    started = time.monotonic()
    done = subprocess.run(shlex.split(TEST_COMMAND), cwd=copy, env=environment(copy))
    if done.returncode != 0:
        sys.exit("The tests fail without any mutant, so no result would mean anything.")
    return time.monotonic() - started


def touches(mutation, changed):
    lines = changed.get(Path(mutation.module_path).as_posix(), set())
    return not lines.isdisjoint(range(mutation.start_pos[0], mutation.end_pos[0] + 1))


def keep_changed(session, changed):
    with use_db(str(session)) as database:
        items = list(database.work_items)
        outside = [item.job_id for item in items if not any(touches(m, changed) for m in item.mutations)]
        if outside:
            skipped = WorkResult(worker_outcome=WorkerOutcome.SKIPPED, output="outside the diff")
            database.set_multiple_results(outside, skipped)
    return {item.job_id for item in items} - set(outside)


def results(session, kept):
    with use_db(str(session), WorkDB.Mode.open) as database:
        specs = {item.job_id: item.mutations[0] for item in database.work_items}
        outcomes = dict(database.results)
    for job in kept:
        outcome = outcomes.get(job)
        status = getattr(getattr(outcome, "test_outcome", None), "value", "not_run")
        yield {
            "file": Path(specs[job].module_path).as_posix(),
            "line": specs[job].start_pos[0],
            "operator": specs[job].operator_name,
            "status": status,
            "diff": outcome.diff if outcome else None,
        }


def mutate(changed, folder):
    copy, config, session = folder / "project", folder / "cosmic.toml", folder / "session.sqlite"
    copy_project(copy)
    limit = max(30, 3 * baseline_seconds(copy))
    config.write_text(
        "[cosmic-ray]\n"
        f"module-path = {json.dumps(sorted(changed))}\n"
        f"timeout = {limit}\n"
        "excluded-modules = []\n"
        f"test-command = {json.dumps(TEST_COMMAND)}\n"
        '[cosmic-ray.distributor]\nname = "local"\n'
    )
    cosmic(copy, "init", str(config), str(session))
    kept = keep_changed(session, changed)
    cosmic(copy, "exec", str(config), str(session))
    return sorted(results(session, kept), key=lambda m: (m["file"], m["line"], m["operator"]))


def main():
    ref = base_ref()
    REPORT.unlink(missing_ok=True)
    changed = changed_lines(git("merge-base", ref, "HEAD").strip())
    if not changed:
        print(f"Nothing to mutate: no changed source lines since {ref}.")
        return
    with tempfile.TemporaryDirectory() as folder:
        mutants = mutate(changed, Path(folder))
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(mutants, indent=1))
    survivors = [m for m in mutants if m["status"] == "survived"]
    print(f"{len(mutants)} mutants on changed lines, {len(survivors)} survived. Report: {REPORT}")
    for m in survivors:
        print(f"{m['file']}:{m['line']}  {m['operator']}")


if __name__ == "__main__":
    main()
