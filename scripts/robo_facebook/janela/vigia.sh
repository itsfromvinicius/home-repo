#!/bin/bash
set -uo pipefail
rede=$1 pagina=$2 chrome=$3 minimo=$4 janela=$5
shift 5
parar=("$@")
aqui=$(cd "$(dirname "$0")" && pwd)
baixo=0 volta=0 dito=
avisar() {
  for quem in chief home-capas-shorts; do
    CREW_HERDR_SESSION=${CREW_HERDR_SESSION:-crew} timeout 60 python3 "$HOME/home-repo/scripts/crew.py" tell "$quem" "Janela de login ($rede): $1"
  done
}
fechar() {
  systemctl --user stop "$pagina" "$chrome"
  timeout 15 "${parar[@]}"
  limpo=$?
  avisar "FECHEI. $1. O dono deve parar e esperar; não tentar de novo."
  [ $limpo = 0 ] || exec "${parar[@]}"
  exit 0
}
while systemctl --user is-active --quiet "$pagina"; do
  livre=$(awk '/^MemAvailable/ {print int($2 / 1024)}' /proc/meminfo)
  if [ "$livre" -lt "$minimo" ]; then baixo=$((baixo + 1)); else baixo=0; fi
  [ "$baixo" -ge 2 ] && fechar "A memória da VPS caiu para $livre MB, abaixo de $minimo"
  if [ $((volta++ % 5)) = 0 ]; then
    falta=$((janela - SECONDS / 60))
    achado=$(python3 -I "$aqui/posts.py" $((falta > 20 ? falta : 20)))
    codigo=$?
    [ $codigo = 1 ] && fechar "Falta menos de 20 min para um post: $achado"
    if [ $codigo != 0 ] && [ "$achado" != "$dito" ]; then avisar "$achado. Continua aberta; fecho 20 min antes de um post."; fi
    dito=$achado
  fi
  sleep 2
done
