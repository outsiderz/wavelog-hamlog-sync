# Wavelog HAMLOG Sync

[![Boosty](https://img.shields.io/badge/Boosty-Support-F15F2C?style=for-the-badge&logo=boosty&logoColor=white)](https://boosty.to/alex_khmelenko/donate) [![DonationAlerts](https://img.shields.io/badge/DonationAlerts-Support-FF9B05?style=for-the-badge)](https://www.donationalerts.com/r/outsiderz)

[Русский](README.ru.md)

Unofficial one-way bridge from Wavelog to HAMLOG.online API v2. Version 0.1.1 candidate; not affiliated with either service. Python 3.10+ on Linux. No third-party Python packages.

## Features and limits

- Read-only Wavelog key; HAMLOG WWPass device authorization (qsos:read qsos:write, no delete permission).
- Incremental ADIF export, UTF-8 byte lengths for HAMLOG, persistent cursor and serialized token rotation.
- Existing matching QSOs are reused by HAMLOG's duplicate matching. This is not a guarantee of exactly-once delivery. A failed page may be replayed. A malformed/rejected record blocks cursor advancement until resolved.
- Only new QSO IDs are tracked. Edits and deletions of old QSOs, QSL confirmations, multiple station profiles per instance and HQSL signing are not synchronized. First run starts at ID 0.
- DNS lookup failures and refused TCP connections defer retries for five minutes. A completed token write can be recovered after interruption. Ambiguous refresh outcomes still require reconnecting; never blindly replay a rotating token. Keep the state directory private and backed up. Do not copy tokens to concurrently running instances.

## Linux / Proxmox VM (systemd)

Run inside a Linux guest, not on the Proxmox host. Requires Python 3.10+, bash, systemd and root for installation. Existing installations are not overwritten.

```sh
sudo bash install.sh
sudoedit /var/lib/wavelog-hamlog-sync/config.json
```

Set your Wavelog base URL, station ID and exact station callsign. Create a read-only API key in Wavelog. Use HTTPS or a trusted private network. Save the key without putting it into shell history:

```sh
sudo -u wavelog-sync bash -c 'umask 077; read -rsp "Wavelog API key: " k; echo; test -n "$k" && printf "%s" "$k" > /var/lib/wavelog-hamlog-sync/wavelog.key'
sudo -u wavelog-sync python3 /opt/wavelog-hamlog-sync/sync.py connect
```

Open the printed URL, enter the user code, sign in with WWPass, select your callsign and authorize. Then run:

```sh
sudo systemctl start wavelog-hamlog-sync.service
sudo journalctl -u wavelog-hamlog-sync.service -n 30
sudo systemctl enable --now wavelog-hamlog-sync.timer
```

The systemd timer uses 60 seconds between runs; change OnUnitInactiveSec with systemctl edit if needed. The config interval applies only to run mode.

To reauthorize, stop the timer, let an active service finish, run connect again and restart the timer. Revoke unused connections in HAMLOG settings. Do not remove the cursor unless you intentionally want to replay history.

## Upgrade / notifications

For a standard systemd installation, run `sudo bash upgrade.sh` from the checked-out new version. It stops the timer, waits for the current run to finish, backs up the old program, replaces only the program and restores the previous timer activity. State, cursor, configuration, tokens and API key are not overwritten. Legacy root-based installs need a separate migration.

Optional: create `/var/lib/wavelog-hamlog-sync/telegram.json` with `{"bot_token":"YOUR_BOT_TOKEN","chat_id":"YOUR_CHAT_ID"}`, owned by wavelog-sync and mode 600 (use the state directory in Docker). The bridge sends one reauthorization alert per uncertain refresh, retrying failed notification delivery no more than hourly. Do not commit the file or send its contents to logs.

## Docker Compose

```sh
mkdir -m 700 state
cp config.example.json state/config.json
# Edit state/config.json and supply your read-only key:
read -rsp 'Wavelog API key: ' k; echo
(umask 077; printf '%s' "$k" > state/wavelog.key); unset k
sudo chown -R 10001:10001 state
sudo chmod 600 state/config.json state/wavelog.key
docker compose build
docker compose run --rm sync connect
docker compose run --rm sync once
docker compose up -d
```

The container needs access to Wavelog and HTTPS to HAMLOG. Stop the running container before reauthorization. Docker state and the systemd state must not be shared. The container runs as UID 10001; adjust filesystem permissions if using rootless Docker.

## Tests

```sh
python3 -m unittest discover -s tests -v
bash -n install.sh
```

These are offline unit tests with mocked APIs. Validate with a real QSO before relying on this bridge for a large log.

## Support the project

If you find this integration useful, you can support its continued development on Boosty or DonationAlerts.

[![Boosty](https://img.shields.io/badge/Boosty-Support-F15F2C?style=for-the-badge&logo=boosty&logoColor=white)](https://boosty.to/alex_khmelenko/donate) [![DonationAlerts](https://img.shields.io/badge/DonationAlerts-Support-FF9B05?style=for-the-badge)](https://www.donationalerts.com/r/outsiderz)
