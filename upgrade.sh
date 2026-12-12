#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
[[ $EUID == 0 ]] || { echo 'Run as root.' >&2; exit 1; }
STATE=/var/lib/wavelog-hamlog-sync
TARGET=/opt/wavelog-hamlog-sync/sync.py
TIMER=wavelog-hamlog-sync.timer
SERVICE=wavelog-hamlog-sync.service
[[ $(systemctl show "$SERVICE" -p User --value) == wavelog-sync ]]
test -f "$TARGET"
test -s "$STATE/config.json"
test -s "$STATE/wavelog.key"
test -f "$STATE/sync.lock"
# Only update standard installations. Do not migrate legacy root-based services.
python3 -c 'from pathlib import Path; compile(Path("sync.py").read_bytes(), "sync.py", "exec")'
was_active=0
if systemctl is-active --quiet "$TIMER"; then was_active=1; fi
backup=
staged=
replaced=0
cleanup() {
  local rc=$?
  trap - EXIT
  if (( rc != 0 && replaced == 1 )); then
    cp -p "$backup/sync.py" "$TARGET.rollback"
    mv -f "$TARGET.rollback" "$TARGET"
  fi
  if [[ -n "$staged" ]]; then rm -f -- "$staged"; fi
  flock -u 9 2>/dev/null || true
  if (( was_active )); then systemctl start "$TIMER" || rc=1; fi
  exit "$rc"
}
trap cleanup EXIT
systemctl stop "$TIMER"
# Never interrupt a running refresh. Wait up to two minutes, then abort.
for ((i=0;i<120;i++)); do
  case "$(systemctl show "$SERVICE" -p ActiveState --value)" in
    inactive|failed) break ;;
    *) sleep 1 ;;
  esac
done
case "$(systemctl show "$SERVICE" -p ActiveState --value)" in
  inactive|failed) ;;
  *) echo 'Service still running; upgrade aborted.' >&2; exit 1 ;;
esac
exec 9<"$STATE/sync.lock"
flock -n 9 || { echo 'Another bridge process is running.' >&2; exit 1; }
umask 077
backup=$(mktemp -d /root/wavelog-hamlog-upgrade.XXXXXXXX)
cp -p "$TARGET" "$backup/sync.py"
staged=$(mktemp /opt/wavelog-hamlog-sync/.sync.py.XXXXXXXX)
install -m 644 -o root -g root sync.py "$staged"
mv -f "$staged" "$TARGET"
replaced=1
staged=
python3 "$TARGET" --help >/dev/null
echo "Upgraded code; state unchanged. Backup: $backup"
