#!/bin/bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
if [[ $EUID != 0 ]]; then echo 'Run as root.' >&2; exit 1; fi
command -v python3 >/dev/null
command -v systemctl >/dev/null
if [[ -e /opt/wavelog-hamlog-sync || -e /etc/systemd/system/wavelog-hamlog-sync.service || -e /var/lib/wavelog-hamlog-sync ]]; then
  echo 'Existing installation or state detected. Refusing to overwrite.' >&2
  exit 1
fi
id wavelog-sync >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin wavelog-sync
install -d -m 755 /opt/wavelog-hamlog-sync
install -m 644 sync.py /opt/wavelog-hamlog-sync/sync.py
install -d -m 700 -o wavelog-sync -g wavelog-sync /var/lib/wavelog-hamlog-sync
install -m 600 -o wavelog-sync -g wavelog-sync config.example.json /var/lib/wavelog-hamlog-sync/config.json
install -m 644 systemd/wavelog-hamlog-sync.{service,timer} /etc/systemd/system/
systemctl daemon-reload
echo 'Installed but not enabled. Configure and authorize as described in README.'
