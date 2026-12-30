set -euo pipefail

pr="$RUNNER_TEMP/pr"
git config core.hooksPath "$GITHUB_WORKSPACE/.githooks"
printf '{}\n' > "$RUNNER_TEMP/tsconfig.json"
test "$(git rev-parse --verify refs/remotes/origin/main)" = "$(git rev-parse HEAD)"
git worktree add -b "$BRANCH" "$pr" "$HEAD_SHA"
test "$(git -C "$pr" rev-parse HEAD)" = "$HEAD_SHA"

for caminho in package.json scripts scripts/freios scripts/freios/node_modules; do
  test ! -L "$pr/$caminho"
done
if [ ! -e "$pr/package.json" ]; then
  printf '\n/package.json\n' >> "$(git rev-parse --git-path info/exclude)"
  printf '{}\n' > "$pr/package.json"
fi
test ! -e "$pr/scripts/freios/node_modules"
cp -R scripts/freios/node_modules "$pr/scripts/freios/"
