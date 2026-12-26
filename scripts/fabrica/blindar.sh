set -euo pipefail
sudo apt-get install -y -q bubblewrap socat
if [ -e /proc/sys/kernel/apparmor_restrict_unprivileged_userns ]; then
  sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0
fi
sudo install -D -m 644 "$(dirname "$0")/claude-gerenciado.json" /etc/claude-code/managed-settings.json
