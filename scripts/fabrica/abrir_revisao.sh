set -euo pipefail

pr="$RUNNER_TEMP/pr"
git config core.hooksPath "$GITHUB_WORKSPACE/.githooks"
printf '{}\n' > "$RUNNER_TEMP/tsconfig.json"
test "$(git rev-parse --verify refs/remotes/origin/main)" = "$(git rev-parse HEAD)"
git clone -q --no-checkout . "$pr"
git -C "$pr" fetch -q "$PWD" '+refs/remotes/origin/*:refs/remotes/origin/*'
for chave in user.name user.email core.hooksPath remote.origin.url; do
  if valor="$(git config "$chave")"; then git -C "$pr" config "$chave" "$valor"; fi
done
cp "$(git rev-parse --git-path info/exclude)" "$pr/.git/info/exclude"
git -C "$pr" checkout -q --no-track -B "$BRANCH" "$HEAD_SHA"
test "$(git -C "$pr" rev-parse HEAD)" = "$HEAD_SHA"

for caminho in package.json scripts scripts/freios scripts/freios/node_modules; do
  test ! -L "$pr/$caminho"
done
if [ ! -e "$pr/package.json" ]; then
  printf '\n/package.json\n' >> "$pr/.git/info/exclude"
  printf '{}\n' > "$pr/package.json"
fi
test ! -e "$pr/scripts/freios/node_modules"
cp -R scripts/freios/node_modules "$pr/scripts/freios/"
