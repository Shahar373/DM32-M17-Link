<!-- SPDX-License-Identifier: MIT -->
# Installing the M17Link Gateway on a Raspberry Pi 5

> **Not yet done on a real Pi.** The scripts were tested in an isolated root on an x86_64 development container
> (Python 3.11 and 3.13), the systemd unit was checked with `systemd-analyze verify` and `systemd-analyze security`,
> and every Python dependency was confirmed to have an aarch64 wheel for CPython 3.11. No service was installed on a
> real Raspberry Pi and no Pi number exists yet ([PERFORMANCE_REPORT.md](PERFORMANCE_REPORT.md)).

## Target

Raspberry Pi 5 (4 or 8 GB), Raspberry Pi OS Bookworm 64-bit (Debian 12, Python 3.11), the DM-32UV on USB. A Pi 4 or
any Debian/Ubuntu machine should do too.

## 1. Packages

```bash
sudo apt update
sudo apt install -y python3-venv python3-dev cmake build-essential git libcodec2-1.0
```

`libcodec2-1.0` is only for voice messages; without it the gateway runs and says voice is unavailable.

## 2. Get the code

```bash
git clone https://github.com/Shahar373/DM32-M17-Link.git
cd DM32-M17-Link
git checkout claude/eloquent-meitner-ukhjdw      # until Phase 10 is merged
```

## 3. Install

```bash
sudo gateway/deploy/install.sh
```

It:
- creates the system user `m17gw` (no shell, no home login) in the `dialout` group (serial ports only);
- makes a virtual environment in `/opt/m17link-gateway/venv` and installs the SDK and the gateway into it;
- builds `libm17link.so` (the C core, MIT) for this CPU and places it next to the SDK (`build-native.sh`);
- writes `/etc/m17link-gateway/gateway.toml` (root:m17gw, 0640) **only if there is none**, with
  `radio.transport = "simulation"`, so a fresh install transmits nothing;
- installs `/etc/systemd/system/m17link-gateway.service` and reloads systemd. It does **not** start or enable it.

| Path | What |
|---|---|
| `/opt/m17link-gateway/venv` | the code |
| `/etc/m17link-gateway/gateway.toml` | the configuration (no secrets) |
| `/etc/m17link-gateway/telegram.token` | only in bot mode: 0600, owned by m17gw |
| `/var/lib/m17link-gateway/` | the database, files, voice, backups (0750, m17gw) |
| `/run/m17link-gateway/` | runtime (created by systemd) |

## 4. Configure

```bash
ls -l /dev/serial/by-id/          # find the radio: use this stable name, not /dev/ttyUSB0
sudoedit /etc/m17link-gateway/gateway.toml
```

Set `gateway.callsign` and, when you are ready for the real radio, `radio.transport = "serial"` and
`radio.port = "/dev/serial/by-id/..."`. Keep `api.bind = "127.0.0.1"` (see remote access below). Then:

```bash
sudo -u m17gw /opt/m17link-gateway/venv/bin/m17link-gateway --config /etc/m17link-gateway/gateway.toml check-config
sudo -u m17gw /opt/m17link-gateway/venv/bin/m17link-gateway --config /etc/m17link-gateway/gateway.toml token create shahar admin
```

## 5. Start

```bash
sudo systemctl enable --now m17link-gateway
systemctl status m17link-gateway
journalctl -u m17link-gateway -f
curl -s http://127.0.0.1:8017/api/v1/livez
```

Open `http://127.0.0.1:8017/` on the Pi (or through the tunnel below) and log in with the token.

The service is `Type=notify` with a 60 s watchdog, restarts on failure, has no capabilities, cannot write outside its
state directory, cannot see /home, and can open only `ttyUSB*`/`ttyACM*` devices
(`systemd-analyze security`: 3.2 "OK").

## 6. Remote access (without exposing the gateway)

The gateway listens on loopback only. To reach it from a laptop or phone:

- **SSH tunnel:** `ssh -L 8017:127.0.0.1:8017 pi@<pi-address>`, then `http://127.0.0.1:8017/` on the laptop.
- **Tailscale:** install Tailscale on the Pi and your devices, then `sudo tailscale serve --bg 8017` publishes the
  loopback port to your tailnet only, over HTTPS (`https://<pi-name>.<tailnet>.ts.net/`). No public port and no change
  to `api.bind`. Being on the tailnet grants nothing by itself: the dashboard and the API still need a token. Do not
  use `tailscale funnel` (that is public).
- Do not port-forward 8017 on a router. If you must bind to another address, `allow_public_bind = true` is required
  on purpose, and you should put TLS in front of it.

## 7. Backups

`/opt/m17link-gateway/bin/backup.sh` (installed by `install.sh`) makes a consistent online copy into
`/var/lib/m17link-gateway/backups` and keeps the newest 14. Run it daily as the service user:

```bash
echo '17 3 * * * m17gw /opt/m17link-gateway/bin/backup.sh' | sudo tee /etc/cron.d/m17link-gateway-backup
```

Copy the backups off the SD card now and then.

## 8. Upgrade

```bash
cd DM32-M17-Link && git pull
sudo gateway/deploy/upgrade.sh
```

Backup first, then new code, rebuilt `libm17link.so`, the unit, restart. The database migrates on start.

## 9. Uninstall

```bash
sudo gateway/deploy/uninstall.sh          # keeps /var/lib/m17link-gateway and /etc/m17link-gateway
sudo gateway/deploy/uninstall.sh --purge  # removes them and the m17gw user too
```

## ARM64 check done in Phase 10 (no Pi)

`pip download --platform manylinux2014_aarch64 --platform manylinux_2_28_aarch64 --python-version 3.11
--only-binary=:all: -r gateway/requirements.txt` resolved every dependency: fastapi, starlette, uvicorn, pydantic
and pyserial are pure Python; `pydantic_core` (manylinux2014_aarch64) and `numpy` (manylinux_2_28_aarch64) have
binary wheels. No compiler is needed for Python packages; only `libm17link.so` is built (C, a few seconds).

## What to check on the real Pi (for Shahar)

1. `install.sh` completes; `systemctl start` gives `active (running)` and `livez` is true.
2. `journalctl` shows `READY=1` timing; `systemctl stop` exits within 20 s.
3. With the radio plugged in and `transport = "serial"`: the Devices page shows its firmware, `armed: false`.
4. Unplug and replug the USB cable: Reconnecting, then connected, without a restart.
5. `python3 tools/gateway_stress.py --quick` on the Pi (simulated radios) for the first real Pi numbers.
