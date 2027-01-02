set -euo pipefail
python=python3
if grep -q 'Teste: ' /tmp/delivery/pr-reply.md; then
  python3 -m venv /tmp/medicao
  python=/tmp/medicao/bin/python
  "$python" -I -m pip install --disable-pip-version-check -r scripts/video/requirements-montar.txt
  "$python" -I -m pip install --disable-pip-version-check "$(grep '^playwright==' scripts/video/requirements.txt)"
  "$python" -I -m playwright install --with-deps webkit chromium
  npm ci --ignore-scripts --prefix .sandcastle
fi
"$python" -m scripts.fabrica.conserto medir
