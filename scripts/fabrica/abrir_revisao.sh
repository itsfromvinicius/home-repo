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

comanda='(^|/)(\.claude|\.mcp\.json|CLAUDE(\.local)?\.md|AGENTS\.md)(/|$)'
comanda+='|^(\.agents|\.sandcastle/\.env|agent-browser\.json|scripts/freios/node_modules)(/|$)'
principal=refs/remotes/origin/main
voltam=()
while IFS= read -r -d '' modos && IFS= read -r -d '' caminho; do
  read -r antes depois _ <<< "${modos#:}"
  arquivo="$pr/$caminho"
  if [[ "$caminho" =~ $comanda ]]; then
    [ "$antes" = 000000 ] || voltam+=("$antes" "$depois" "$caminho")
    [ "$depois" != 000000 ] || continue
    git -C "$pr" update-index --skip-worktree -- "$caminho"
    rm -rf -- "$arquivo"
  elif [ "$depois" = 120000 ]; then
    git -C "$pr" update-index --skip-worktree -- "$caminho"
    rm -- "$arquivo"
    git -C "$pr" cat-file blob "HEAD:$caminho" > "$arquivo"
  fi
done < <(git -C "$pr" diff --raw --no-renames -z "$principal" HEAD)
set -- "${voltam[@]}"
while [ "$#" -gt 0 ]; do
  antes="$1" depois="$2" caminho="$3" arquivo="$pr/$3"
  shift 3
  mkdir -p -- "$(dirname "$arquivo")" 2>/dev/null || continue
  if [ "$depois" = 000000 ]; then
    printf '/%s\n' "$(sed 's/[][*?\\ ]/\\&/g' <<< "$caminho")" >> "$pr/.git/info/exclude"
  fi
  rm -rf -- "$arquivo"
  case "$antes" in
    100*) git -C "$pr" cat-file blob "$principal:$caminho" > "$arquivo" ;;
    120000) ln -s -- "$(git -C "$pr" cat-file blob "$principal:$caminho")" "$arquivo" ;;
  esac
done
[ -f "$pr/.sandcastle" ] || mkdir -p "$pr/.sandcastle/.env"

if [ ! -e "$pr/package.json" ]; then
  printf '\n/package.json\n' >> "$pr/.git/info/exclude"
  printf '{}\n' > "$pr/package.json"
fi
if [ -d "$pr/scripts/freios" ]; then
  cp -R scripts/freios/node_modules "$pr/scripts/freios/"
fi
