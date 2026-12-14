# Installing on a Raspberry Pi 5

> These steps have **not yet been run on a physical Raspberry Pi**. The installer, upgrade, rollback, backup, restore
> and uninstall scripts were tested in temporary staging roots on x86-64 (`tests/home_station/test_hs_install.py`).
> A full staging install, including the virtual environment and the native core build, was also run on x86-64.
> Please report anything that differs on the Pi (HANDOFF.md says what to send).

## 0. What you need

* Raspberry Pi 5, 64-bit Raspberry Pi OS (bookworm or trixie), the official 5 V / 5 A supply, an SSD if possible.
* Profile A: an SDRplay RSP1A or RSP1B and **one** driver stack, which you install yourself from sdrplay.com (see
  HARDWARE_SUPPORT.md): SDRconnect headless (recommended), or the SDRplay API + SoapySDRPlay3.
* Profile B: a DM32 and the existing M17Link Gateway, already installed and working (`gateway/deploy/`).

## 1. System packages

```bash
sudo apt update
```

```bash
sudo apt install -y python3 python3-venv python3-dev build-essential cmake git
```

For Soapy only:

```bash
sudo apt install -y python3-soapysdr soapysdr-tools libsoapysdr-dev
```

## 2. Check before installing (read-only)

From a checkout of the repository:

```bash
tools/home_station/install.sh --dry-run
```

This prints every step and changes nothing.

```bash
PYTHONPATH=home_station:gateway:sdr python3 -m m17link_home discover
```

Discovery is read-only. It lists receivers, serial adapters, libraries, services and lock owners.

## 3. Install

```bash
sudo tools/home_station/install.sh
```

Profile A (receive-only) is the default. For Profile B:

```bash
sudo tools/home_station/install.sh --profile gateway
```

The installer:

* stages `/opt/m17link-home/releases/<version>-<time>/` with a SHA-256 manifest, a Python virtual environment and
  the native core, and points `/opt/m17link-home/current` at it;
* installs `/opt/m17link-home/bin/m17link-home` (launcher) and the maintenance scripts;
* creates the `m17link` system user (no login shell, in `plugdev`);
* writes `/etc/m17link-home/home.toml` and `sdr_rx.toml` **only if they do not exist**. An existing file is never
  touched: a newer example is written beside it as `*.example-<version>`;
* installs the systemd units, the backup timer and `/etc/tmpfiles.d/m17link-home.conf`;
* **does not start anything** (unless `--enable`), **creates no token and no password**, does not ask for a Telegram
  token, and opens no firewall or router port.

From a release tarball, with integrity check and version pin:

```bash
sudo tools/home_station/install.sh --tarball m17link-home-0.1.0.tar.gz --sha256 <hex> --version 0.1.0
```

`tools/home_station/release.sh` makes such a tarball and its `.sha256` from a commit. An offline install can use
`--wheelhouse DIR`.

## 4. Configure

`/etc/m17link-home/home.toml` holds the station settings. It contains no secrets.

* `[station] profile` is `receive-only` or `gateway`. `language` is `en` or `he`.
* `[dashboard] bind = "127.0.0.1"`, `port = 8020`. For access from other machines, see TAILSCALE.md and SECURITY.md.
* `[receiver] sdr_config = "/etc/m17link-home/sdr_rx.toml"` (Profile A).
* `[gateway] url`, `token_file` (Profile B; a gateway **viewer** token):

```bash
sudo install -m 0600 -o m17link -g m17link /dev/null /etc/m17link-home/gateway-viewer.token
```

```bash
sudo /opt/m17link-gateway/venv/bin/m17link-gateway --config /etc/m17link-gateway/gateway.toml token create home-station viewer | sudo tee /etc/m17link-home/gateway-viewer.token >/dev/null
```

Token files must be owned by `m17link` with mode 0600. The station refuses a token file that other users can read.

`/etc/m17link-home/sdr_rx.toml` is the existing SDR receiver's own configuration format (`sdr/m17link_sdr`). Set
`source` (`sdrconnect` or `soapy`), `channel_hz`, and for SDRconnect its `port`. Telegram is **off** and the
allow-list is **empty** by default. To forward:

1. Put the bot token in a file **you** create, owned by `m17link` with mode 0600 (for example
   `/etc/m17link-home/telegram.token`), and set `token_file` to it. The receiver refuses a token file that
   others can read.
2. Set `chat_id`, `enabled = true`, and list the callsigns in `allowed_sources`. Only those are ever forwarded, and
   only messages labelled LIVE.

Check:

```bash
sudo /opt/m17link-home/bin/m17link-home --config /etc/m17link-home/home.toml check-config
```

```bash
sudo /opt/m17link-home/bin/preflight.sh
```

## 5. Start

```bash
sudo systemctl enable --now m17link-home-receiver.service m17link-home.service m17link-home-backup.timer
```

For Profile B, leave out `m17link-home-receiver.service`. Then create a dashboard admin token. It is shown once,
and it expires (7 days by default; `--ttl` in hours, at most 90 days):

```bash
sudo /opt/m17link-home/bin/m17link-home --config /etc/m17link-home/home.toml token create my-laptop admin
```

Open `http://127.0.0.1:8020/` on the Pi. From your laptop, use an SSH tunnel:

```bash
ssh -L 8020:127.0.0.1:8020 pi@<pi-address>
```

Or use Tailscale (TAILSCALE.md).

## 6. Upgrade, rollback, uninstall

```bash
sudo /opt/m17link-home/bin/upgrade.sh --source /path/to/new/checkout
```

The upgrade takes a backup, stages the new release, checks the existing configuration with the new code, restarts
the units that were running, and checks health. If the check or the health test fails, it **rolls back
automatically**.

```bash
sudo /opt/m17link-home/bin/rollback.sh --list
```

```bash
sudo /opt/m17link-home/bin/rollback.sh
```

Before switching, a rollback checks the target release's manifest and refuses a modified release. If the newer
release had already migrated the database, add `--restore-db <backup>`: an older release refuses a newer schema
rather than guessing.

```bash
sudo /opt/m17link-home/bin/uninstall.sh
```

This removes programs and units. **Configuration and data are kept.** Deleting them needs `--purge-data` and/or
`--purge-config` together with `--yes-delete-my-data`. Copy your backups elsewhere first.

Every script accepts `--dry-run` and `--root DIR` (staging).

## Transmit safety

The home station never transmits and holds no transmit authorization. Upgrades, rollbacks and restarts do not touch
the gateway's TX state. The gateway itself resets TX authorization on every restart, and nothing here restores it.
