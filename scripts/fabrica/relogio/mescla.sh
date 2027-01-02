#!/bin/bash
set -euo pipefail
cd "${STATE_DIRECTORY:?}"
: "${GH_TOKEN:?}"
restam=$(gh api rate_limit --jq .resources.core.remaining)
echo "API REST: restam $restam"
[[ $restam =~ ^[0-9]+$ ]] && (( restam >= 1000 )) || exit 0
repo="repos/$GITHUB_REPOSITORY"
sha=$(gh api "$repo/git/ref/heads/main" --jq .object.sha)
[[ $sha =~ ^[0-9a-f]{40}$ ]]
if [[ ! -d "$sha" ]]; then
    pasta=$(mktemp -d ./main.XXXXXXXX)
    trap 'rm -rf -- "$pasta"' EXIT
    gh api "$repo/tarball/$sha" | tar -xz --strip-components=1 -C "$pasta"
    mv "$pasta" "$sha"
    for antiga in */; do
        if [[ $antiga =~ ^[0-9a-f]{40}/$ && $antiga != "$sha/" ]]; then
            rm -rf -- "$antiga"
        fi
    done
fi
cd "$sha"
echo "origin/main $sha"
exec python3 -m scripts.fabrica.mescla_vps
