#!/bin/bash
set -euo pipefail
tela=$1 auth=$2 soquete=$3 senha=$4 porta=$5 unidade=$6 nome=$7
x11vnc -norc -display "$tela" -auth "$auth" -rfbport 0 -unixsock "$soquete" -nopw -forever -shared -noxdamage -xkb -add_keysyms -nosel -noprimary -nolookup -no6 -quiet >/dev/null 2>&1 &
for _ in $(seq 40); do [ -S "$soquete" ] && break; sleep .25; done
exec "$HOME/video-venv/bin/python" -I -B "$(dirname "$0")/pagina.py" "$soquete" "$senha" "$porta" "$unidade" "$nome"
