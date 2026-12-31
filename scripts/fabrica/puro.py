import re
import subprocess


def merge_puro(pr, anterior):
    head = pr["head"]["sha"]
    base = pr["base"].get("sha")
    if not all(re.fullmatch("[0-9a-f]{40}", sha or "") for sha in (head, anterior, base)):
        return False

    def git(*args):
        return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.strip()

    try:
        git("fetch", "--no-tags", "--no-recurse-submodules", "origin", f"refs/pull/{int(pr['number'])}/head")
        if git("show", "-s", "--format=%P", head) != f"{anterior} {base}":
            return False
        return git("merge-tree", "--write-tree", anterior, base) == git("show", "-s", "--format=%T", head)
    except subprocess.CalledProcessError:
        return False
