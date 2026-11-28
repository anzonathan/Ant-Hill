#!/usr/bin/env bash
# Deploy the Anthill bridge to every MasterPi in the swarm and check each one.
#
#   deploy/deploy_swarm.sh 192.168.1.41 192.168.1.42 ...      # or hostnames
#   deploy/deploy_swarm.sh --check 192.168.1.41               # health check only
#
# Needs passwordless SSH as `pi` (ssh-copy-id) on each robot. Set SSH_KEY to pick a key
# (default ~/.ssh/id_ed25519_masterpi if it exists). Per robot it:
#   1. copies deploy/masterpi/* to /home/pi/anthill/
#   2. installs the motors-off-at-boot safety unit and the anthill-bridge service
#   3. stops Hiwonder's app (masterpi.service), enables and restarts the bridge
#   4. checks battery, cameras, and that the bridge answers a zero-velocity UDP command
# The wheels never move: the only command sent is v=0, w=0.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
SRC="$HERE/masterpi"
CHECK_ONLY=0
if [[ "${1:-}" == "--check" ]]; then CHECK_ONLY=1; shift; fi
if [[ $# -eq 0 ]]; then
  sed -n '2,13p' "$0"; exit 2
fi

KEY="${SSH_KEY:-$HOME/.ssh/id_ed25519_masterpi}"
SSH_OPTS=(-o BatchMode=yes -o ConnectTimeout=5)
[[ -f "$KEY" ]] && SSH_OPTS+=(-i "$KEY" -o IdentitiesOnly=yes)

probe() {  # host -> prints the bridge's reply to a zero command, or fails
  python3 - "$1" <<'EOF'
import json, socket, sys
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(1.0)
for _ in range(3):
    s.sendto(json.dumps({"v": 0, "w": 0, "seq": 1}).encode(), (sys.argv[1], 9100))
    try:
        r = json.loads(s.recv(4096)); print("battery %.2f V, sonar %.2f m" % (r["battery"], r["range"])); break
    except socket.timeout:
        continue
else:
    sys.exit("no reply on UDP 9100")
EOF
}

ok=(); bad=()
for host in "$@"; do
  echo "== $host"
  if [[ $CHECK_ONLY -eq 0 ]]; then
    if ! ssh "${SSH_OPTS[@]}" "pi@$host" 'mkdir -p /home/pi/anthill' \
      || ! scp -q "${SSH_OPTS[@]}" "$SRC"/* "pi@$host:/home/pi/anthill/"; then
      echo "   copy failed"; bad+=("$host"); continue
    fi
    ssh "${SSH_OPTS[@]}" "pi@$host" 'set -e
      cd /home/pi/anthill
      sudo install -m 644 motors_off_at_boot.service anthill-bridge.service /etc/systemd/system/
      sudo systemctl daemon-reload
      sudo systemctl disable --now masterpi.service 2>/dev/null || true
      # an older hand-started copy of the server holds the UDP port
      sudo pkill -f "[p]ython3 /home/pi/masterpi_server.py" 2>/dev/null || true
      sudo systemctl enable motors_off_at_boot.service anthill-bridge.service >/dev/null
      sudo systemctl restart anthill-bridge.service
      sleep 6
      systemctl is-active anthill-bridge.service' || { echo "   install failed"; bad+=("$host"); continue; }
  fi
  ssh "${SSH_OPTS[@]}" "pi@$host" 'bash /home/pi/anthill/bringup.sh 2>/dev/null | grep -v "^uptime" || true' \
    | sed 's/^/   /' || true
  if reply="$(probe "$host")"; then echo "   bridge OK: $reply"; ok+=("$host"); else
    echo "   bridge not answering (journalctl -u anthill-bridge on the robot)"; bad+=("$host"); fi
done

echo
echo "ready: ${ok[*]:-none}"
[[ ${#bad[@]} -eq 0 ]] || { echo "FAILED: ${bad[*]}"; exit 1; }
args=(); for h in "${ok[@]}"; do args+=(--robot "$h"); done
echo "run:   uv run anthill run --backend real --web --llm ${args[*]}"
