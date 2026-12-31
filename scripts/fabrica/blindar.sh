set -euo pipefail
sudo apt-get install -y -q bubblewrap socat
if [ -e /proc/sys/kernel/apparmor_restrict_unprivileged_userns ]; then
  sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0
fi
pasta="${1:-.}"
if [ "$#" -gt 1 ]; then shift; else set -- "$pasta"; fi
config="$(mktemp)"
python3 -I "$(dirname "$0")/cercar.py" "$@" > "$config"
sudo install -D -m 644 "$config" /etc/claude-code/managed-settings.json
rm "$config"
[ -e "$pasta/package.json" ] || echo '{}' > "$pasta/package.json"
printf '/%s\n' package.json .bash_profile .bashrc .gitconfig .idea .mcp.json .profile .ripgreprc .vscode .zprofile .zshrc \
  .claude/settings.json .claude/settings.local.json >> "$(git -C "$pasta" rev-parse --path-format=absolute --git-path info/exclude)"
