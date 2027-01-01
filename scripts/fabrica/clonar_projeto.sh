set -euo pipefail
destino="$RUNNER_TEMP/projeto"
git clone -q "https://github.com/$PROJETO.git" "$destino"
cd "$destino"
git config user.name "agent-factory[bot]"
git config user.email "48294278+itsfromvinicius@users.noreply.github.com"
git update-ref refs/fabrica/base "$BASE"
git checkout -q -B fabrica "$BASE"
if [ "$#" -gt 0 ]; then
  git fetch -q --no-tags "$1" HEAD
  git reset -q --hard FETCH_HEAD
fi
