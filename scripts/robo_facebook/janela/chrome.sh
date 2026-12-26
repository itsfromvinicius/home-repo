#!/bin/bash
set -euo pipefail
tela=$1 auth=$2 perfil=$3
shift 3
Xvfb "$tela" -screen 0 "${TAMANHO}x24" -nolisten tcp -auth "$auth" >/dev/null 2>&1 &
for _ in $(seq 40); do [ -S "/tmp/.X11-unix/X${tela#:}" ] && break; sleep .25; done
export DISPLAY=$tela XAUTHORITY=$auth DBUS_SESSION_BUS_ADDRESS=disabled:
exec /usr/bin/google-chrome --user-data-dir="$perfil" --no-first-run --no-default-browser-check --password-store=basic --window-position=0,0 --window-size="${TAMANHO/x/,}" "$@" >/dev/null 2>&1
