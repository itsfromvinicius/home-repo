set -euo pipefail
sudo apt-get install -y -q bubblewrap socat
if [ -e /proc/sys/kernel/apparmor_restrict_unprivileged_userns ]; then
  sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0
fi
sudo mkdir -p /etc/claude-code
jq --arg url "${1:-https://api.anthropic.com}" '.env.ANTHROPIC_BASE_URL = $url' "$(dirname "$0")/claude-gerenciado.json" \
  | sudo tee /etc/claude-code/managed-settings.json
