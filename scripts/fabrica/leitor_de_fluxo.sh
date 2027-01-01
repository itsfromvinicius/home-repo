#!/usr/bin/env bash
set -euo pipefail

[ "${FLUXOS_ABERTOS:-}" = sim ] || exit 0
python3 -I -c 'import yaml' 2>/dev/null && exit 0
python3 -I -m pip install --quiet --disable-pip-version-check --break-system-packages --only-binary :all: 'pyyaml==6.0.3' ||
  echo "::warning::Sem o leitor de YAML, todo fluxo alterado será recusado."
