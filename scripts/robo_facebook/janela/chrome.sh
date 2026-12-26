#!/bin/bash
set -euo pipefail
tela=$1 auth=$2 perfil=$3 pasta=$4
shift 4
Xvfb "$tela" -screen 0 "${TAMANHO}x24" -nolisten tcp -auth "$auth" >/dev/null 2>&1 &
for _ in $(seq 40); do [ -S "/tmp/.X11-unix/X${tela#:}" ] && break; sleep .25; done
export DISPLAY=$tela XAUTHORITY=$auth DBUS_SESSION_BUS_ADDRESS=disabled:
OPCOES=(--no-first-run --no-default-browser-check --password-store=basic --window-position=0,0 --window-size="${TAMANHO/x/,}")
parando=
/usr/bin/google-chrome --user-data-dir="$perfil" "${OPCOES[@]}" "$@" >/dev/null 2>&1 &
chrome=$!
echo "$chrome" > "$pasta/chrome.pid"
trap 'parando=1; kill "$chrome" 2>/dev/null || true' TERM
while kill -0 "$chrome" 2>/dev/null; do wait "$chrome" || true; done
rm -f "$pasta/chrome.pid"
[ -z "$parando" ] && [ -e "$pasta/roteiro" ] || exit 0
rm -f "$pasta/roteiro"
exec "$HOME/video-venv/bin/python" -I -B "$(dirname "$0")/roteiro.py" "$perfil" "$pasta" "${OPCOES[@]}"
