#!/bin/bash
set -euo pipefail
G=$(cd "$(dirname "$0")" && pwd)
REDES="facebook tiktok"
REDE=facebook
case "${1:-}" in facebook | tiktok) REDE=$1 && shift ;; esac
case $REDE in
facebook) NOME=Facebook TELA=:97 PORTA=4541 PUB=8474 DEPURAR=9237 ;;
tiktok) NOME=TikTok TELA=:98 PORTA=4542 PUB=8475 DEPURAR=9238 ;;
esac
D=$HOME/.local/share/robo-$REDE
CORRE=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
R=$CORRE/robo-$REDE
TRANCA=$CORRE/robo-facebook
CONTAS=$HOME/video-dados/contas-das-redes.md
CHROME=robo-$REDE-chrome
LOGIN=robo-$REDE-login
VIGIA=robo-$REDE-vigia
LIVRE_MB=1500
FECHA_MB=800
JANELA_MIN=60
RESPOSTA_S=5
TETO=(-p CPUQuota=100% -p MemoryMax=2G -p MemorySwapMax=0 --nice=15 --collect --quiet)
umask 077
mkdir -p "$D/perfil/Default" "$R" "$TRANCA"
chmod 700 "$D" "$D/perfil" "$R" "$TRANCA"

trancar() {
  exec 9>"$TRANCA/tranca"
  flock "$@" 9 || { echo "ESPERA: outro comando da janela de login está em andamento"; exit 1; }
}
ativo() { systemctl --user is-active --quiet "$1.service"; }
uma_por_vez() {
  local outra
  for outra in $REDES; do
    [ "$outra" != "$REDE" ] && ativo "robo-$outra-chrome" && { echo "JÁ EM USO: a janela de outra rede está aberta; feche com: login.sh $outra parar"; exit 1; }
  done
  return 0
}
porta_de_pe() { curl -s -m $RESPOSTA_S -o /dev/null "http://127.0.0.1:$DEPURAR/json/version"; }
folga() {
  local livre carga
  livre=$(awk '/^MemAvailable/ {print int($2 / 1024)}' /proc/meminfo)
  carga=$(cut -d" " -f1-2 /proc/loadavg)
  echo "máquina: ${livre} MB livres, carga $carga"
  [ "$livre" -ge "$LIVRE_MB" ] && return 0
  echo "SEM FOLGA: preciso de $LIVRE_MB MB livres"
  return 1
}
fechar_chrome() {
  systemctl --user stop "$CHROME.service" 2>/dev/null || true
  for _ in $(seq 60); do
    [ "$(systemctl --user show -p LoadState --value "$CHROME.service")" = not-found ] && break
    systemctl --user reset-failed "$CHROME.service" 2>/dev/null || true
    sleep .25
  done
}
conta_gravada() {
  python3 -I - "$D/perfil/Default/Cookies" <<'PY'
import sqlite3, sys
try:
    banco = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True, timeout=1)
    nomes = {n for (n,) in banco.execute("SELECT name FROM cookies WHERE host_key = '.facebook.com' AND name IN ('c_user', 'xs')")}
except sqlite3.Error:
    nomes = set()
sys.exit(nomes != {"c_user", "xs"})
PY
}
abrir_chrome() {
  fechar_chrome
  rm -f "$R/roteiro" "$R/roteiro.sock" "$R/porta"
  [ -s "$D/perfil/Default/Preferences" ] || echo '{"credentials_enable_service":false,"profile":{"password_manager_enabled":false},"autofill":{"profile_enabled":false,"credit_card_enabled":false},"translate":{"enabled":false},"browser":{"check_default_browser":false}}' > "$D/perfil/Default/Preferences"
  rm -f "$R/xauth"
  xauth -q -f "$R/xauth" add "$TELA" . "$(mcookie)" 2>/dev/null
  systemd-run --user --unit="$CHROME" "${TETO[@]}" -p CPUWeight="${PESO:-100}" --setenv=TAMANHO="$TAMANHO" -p KillMode=mixed -p TimeoutStopSec=15 -p RuntimeMaxSec="$PRAZO" \
    -p "ExecStopPost=-/usr/bin/rm -f $D/senha $R/entrada.html" -- "$G/chrome.sh" "$TELA" "$R/xauth" "$D/perfil" "$R" "$@"
}
fechar_pagina() {
  systemctl --user stop "$LOGIN.service" 2>/dev/null || true
  rm -f "$D/senha" "$R/vnc.sock" "$R/entrada.html"
}
parar_tudo() {
  fechar_pagina
  fechar_chrome
  rm -rf "$R/fotos"
  rm -f "$R/xauth" "$R/roteiro" "$R/roteiro.sock" "$R/chrome.pid" "$R/porta"
}
desfazer() {
  trap - EXIT
  parar_tudo
  tailscale serve --https=$PUB off >/dev/null 2>&1 || true
  echo "ERRO: a página não subiu; desliguei tudo"
  exit 1
}
escrever_entrada() {
  if [ "$REDE" = tiktok ]; then
    echo '<!doctype html><script>location.replace("https://www.tiktok.com/login")</script>' > "$R/entrada.html"
    return
  fi
  python3 -I - "$CONTAS" > "$R/entrada.html" <<'PY'
import json, re, sys
from pathlib import Path
from urllib.parse import quote
email = re.search(r"^E-mail para tudo:\s*(\S+@\S+)", Path(sys.argv[1]).read_text(encoding="utf-8"), re.M)[1]
print(f"<!doctype html><script>location.replace({json.dumps('https://www.facebook.com/login/?email=' + quote(email))})</script>")
PY
}

case "${1:-}" in
ligar)
  trancar -n
  ativo "$CHROME" && { echo "JÁ EM USO: o Chrome do $NOME está aberto; feche com: login.sh $REDE parar"; exit 1; }
  uma_por_vez
  python3 -I "$G/posts.py" "$JANELA_MIN" || { echo "ESPERA: não abri nada; preciso de $JANELA_MIN min sem post"; exit 1; }
  folga
  trap desfazer EXIT
  trap "exit 1" INT TERM HUP
  fechar_pagina
  fechar_chrome
  escrever_entrada
  python3 -I -c 'import secrets; a="abcdefghjkmnpqrstuvwxyz23456789"; print("-".join("".join(secrets.choice(a) for _ in range(5)) for _ in range(4)))' > "$D/senha"
  PRAZO=45min PESO=500 TAMANHO=540x960 abrir_chrome "file://$R/entrada.html"
  for _ in $(seq 40); do [ -S "/tmp/.X11-unix/X${TELA#:}" ] && break; sleep .25; done
  systemd-run --user --unit="$LOGIN" "${TETO[@]}" -p CPUWeight=500 -p RuntimeMaxSec=40min -p TimeoutStopSec=5 -p UMask=0077 \
    -p "ExecStopPost=-/usr/bin/tailscale serve --https=$PUB off" -p "ExecStopPost=-/usr/bin/systemctl --user --no-block stop $CHROME.service" \
    -p "ExecStopPost=-/usr/bin/rm -f $D/senha $R/entrada.html $R/roteiro $R/roteiro.sock $R/vnc.sock" -p "ExecStopPost=-/usr/bin/rm -rf $R/fotos" -p StandardOutput=null -p StandardError=journal \
    -- "$G/pagina.sh" "$TELA" "$R/xauth" "$R/vnc.sock" "$D/senha" "$PORTA" "$LOGIN.service" "$NOME"
  for _ in $(seq 60); do curl -s -m $RESPOSTA_S -o /dev/null "http://127.0.0.1:$PORTA/" && break; sleep .5; done
  curl -s -m $RESPOSTA_S -o /dev/null "http://127.0.0.1:$PORTA/"
  systemctl --user stop "$VIGIA.service" 2>/dev/null || true
  systemd-run --user --unit="$VIGIA" --collect --quiet -p Restart=on-failure -p RuntimeMaxSec=45min --setenv=PATH="$PATH" -- "$G/vigia.sh" "$REDE" "$LOGIN.service" "$CHROME.service" "$FECHA_MB" "$JANELA_MIN" "$G/login.sh" "$REDE" parar
  tailscale serve --bg --https=$PUB "http://127.0.0.1:$PORTA" >/dev/null
  echo "no ar: https://$(tailscale status --json | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))'):$PUB/"
  trap - EXIT
  echo "senha no arquivo: $D/senha" ;;
abrir-porta)
  trancar -n
  ativo "$LOGIN" && { echo "ESPERA: a página de login do $NOME está ligada"; exit 1; }
  uma_por_vez
  folga || exit 1
  PRAZO=20min TAMANHO=1280x960 abrir_chrome about:blank --remote-debugging-address=127.0.0.1 --remote-debugging-port=$DEPURAR
  touch "$R/porta"
  for _ in $(seq 60); do porta_de_pe && { echo "porta: 127.0.0.1:$DEPURAR"; exit 0; }; sleep .5; done
  fechar_chrome
  echo "ERRO: o Chrome não abriu a porta"
  exit 1 ;;
fechar-porta)
  trancar -w 150
  [ -e "$R/porta" ] || exit 0
  fechar_chrome
  rm -f "$R/porta" "$R/xauth" ;;
roteiro)
  [ "$REDE" = facebook ] || { echo "RECUSADO: o roteiro da chave só existe no Facebook"; exit 1; }
  trancar -n
  ativo "$LOGIN" && ativo "$CHROME" || { echo "ESPERA: o roteiro só existe com a página de login ligada"; exit 1; }
  [ -S "$R/roteiro.sock" ] && { echo "o roteiro já está ligado"; exit 0; }
  codigo=0
  python3 -I "$G/posts.py" "$JANELA_MIN" || codigo=$?
  case $codigo in 0 | 3) ;; *) echo "ESPERA: não troquei de mãos; nada foi fechado"; exit 1 ;; esac
  for _ in $(seq 50); do conta_gravada && break; sleep 1; done
  conta_gravada || { echo "ESPERA: o login ainda não está gravado; nada foi fechado"; exit 1; }
  touch "$R/roteiro"
  kill "$(cat "$R/chrome.pid")"
  for _ in $(seq 80); do [ -S "$R/roteiro.sock" ] && exec "$0" pedir estado; sleep .5; done
  parar_tudo
  echo "ERRO: o roteiro não abriu"
  exit 1 ;;
pedir)
  shift
  python3 -I - "$R/roteiro.sock" "$@" <<'PY'
import json, socket, sys
s = socket.socket(socket.AF_UNIX)
s.settimeout(60)
try:
    s.connect(sys.argv[1])
except OSError:
    sys.exit("ESPERA: o roteiro não está ligado")
s.sendall(json.dumps(sys.argv[2:]).encode())
print(s.recv(65536).decode())
PY
  ;;
parar)
  trancar -w 150
  parar_tudo
  echo "página e Chrome desligados" ;;
estado)
  echo "chrome: $(systemctl --user is-active "$CHROME.service" || true)"
  echo "página: $(systemctl --user is-active "$LOGIN.service" || true)" ;;
*) echo "uso: login.sh [facebook|tiktok] ligar|roteiro|pedir ...|abrir-porta|fechar-porta|parar|estado"; exit 1 ;;
esac
