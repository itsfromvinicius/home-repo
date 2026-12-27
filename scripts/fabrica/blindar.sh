set -euo pipefail
sudo apt-get install -y -q bubblewrap socat
if [ -e /proc/sys/kernel/apparmor_restrict_unprivileged_userns ]; then
  sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0
fi
sudo install -D -m 644 "$(dirname "$0")/claude-gerenciado.json" /etc/claude-code/managed-settings.json
pasta="${1:-.}"
[ -e "$pasta/package.json" ] || echo '{}' > "$pasta/package.json"
printf '/%s\n' package.json .bash_profile .bashrc .gitconfig .idea .mcp.json .profile .ripgreprc .vscode .zprofile .zshrc \
  .claude/settings.json .claude/settings.local.json >> "$(git -C "$pasta" rev-parse --path-format=absolute --git-path info/exclude)"
