<!-- SPDX-License-Identifier: MIT -->
# Raspberry Pi gateway: deploy and roll back

The operator runs these commands on the Pi. **Nothing here has been run on a Pi with FP2.1.** The present RSP1B gateway keeps working until you
do step 4, and step 4 can be undone.

| Installation | Use this part |
|---|---|
| Checkout `~/m17link/FP2` with user units (the operator's Pi, `oldsdr`) | [Checkout](#checkout) |
| Release under `/opt/m17link-gateway` with a system service | [Release under /opt](#release-under-opt) |

Kept in both: configuration, SQLite database, recordings, Telegram settings, tokens. The database schema is 7 in FP2, in the RSP1B branch and in
FP2.1, so nothing is converted.

## Checkout

### 1. Record the present state and back up

Before anything is fetched:

```bash
cd ~/m17link/FP2 && git status --short && git rev-parse HEAD | tee ~/m17link/before-fp21.txt
```

If `git status` lists files, stop and look at them. Then:

```bash
cd ~/m17link/FP2 && PYTHONPATH=gateway/vgw .venv/bin/python -m m17link_vgw backup --config ~/m17link/rsp1b-gateway.toml --out ~/m17link/before-fp21.sqlite3
```
```bash
cp -p ~/m17link/rsp1b-gateway.toml ~/m17link/rsp1b-gateway.before-fp21.toml
```

The backup holds the database only. Recordings (`voice/`), maps, `tokens.json` and the Telegram token file stay in place. To have a second copy
of the recordings, copy the `voice` folder of your `data_dir`.

### 2. Try it beside the running gateway

A second folder, the simulator, another port. The running service is not touched and nothing is received or sent.

```bash
cd ~/m17link/FP2 && git fetch origin integration/field-preview-2.1 && git worktree add --detach ~/m17link/FP21-try FETCH_HEAD
```
```bash
bash ~/m17link/FP21-try/gateway/scripts/build_frontend.sh
```
```bash
cd ~/m17link/FP21-try && PYTHONPATH=gateway/vgw ~/m17link/FP2/.venv/bin/python -m m17link_vgw check-config --config ~/m17link/rsp1b-gateway.toml
```
```bash
cd ~/m17link/FP21-try && PYTHONPATH=gateway/vgw ~/m17link/FP2/.venv/bin/python -m m17link_vgw sim --port 8490 --data /tmp/fp21-try
```

`build_frontend.sh` needs Node 20 or newer. Open port 8490 on the Pi, or through an SSH tunnel. Ctrl+C ends it.

### 3. Remove the trial

```bash
cd ~/m17link/FP2 && git worktree remove --force ~/m17link/FP21-try
```

### 4. Switch

```bash
cd ~/m17link/FP2 && git switch integration/field-preview-2.1 && bash gateway/scripts/build_frontend.sh
```
```bash
systemctl --user restart m17link-rsp1b-rx.service
```
```bash
systemctl --user status m17link-rsp1b-rx.service
```

No Python package or C library changed between the RSP1B branch and FP2.1. The unit file only gained a `UMask`; copy it again if you want that. Reload the page
in the browser, then do [stage 3 of the checklist](HARDWARE_COMMISSIONING.md#stage-3-the-pi-still-receive-only-with-the-rsp1b).

### Rollback

1. If you added `[maps]` to the configuration, remove it: older versions refuse a section they do not know. Or put the saved file back:

```bash
cp -p ~/m17link/rsp1b-gateway.before-fp21.toml ~/m17link/rsp1b-gateway.toml
```

2. Go back and restart:

```bash
cd ~/m17link/FP2 && git switch --detach "$(cat ~/m17link/before-fp21.txt)" && bash gateway/scripts/build_frontend.sh
```
```bash
systemctl --user restart m17link-rsp1b-rx.service
```

The database needs no restore. Put `before-fp21.sqlite3` back only if the database itself is damaged, with the service stopped, and keep the damaged file.
Everything received since the backup would be missing.

## Optional settings

| Setting | Default | Effect |
|---|---|---|
| `[maps] online = true` | off | the browser may load OpenStreetMap streets after you choose them; the map provider sees the browser's address and the area. [Details](../../gateway/docs/CONTROL_CENTER.md) |
| `[location] telegram_sources` | `[]` | stations whose position may go to Telegram. **On the RSP1B `[]` means nobody. On other backends `[]` does not restrict**, so the DM32 profile names the station |
| `[radio.rsp1b] voice_record`, `voice_telegram` | off | store calls; forward them |

## Changing from the RSP1B to a DM32

Not part of the upgrade. [DM32_BRINGUP.md](../../gateway/docs/hardware/DM32_BRINGUP.md), after stages 1 to 3 of the checklist. These RSP1B limits have no counterpart
on the DM32 backend: `allowed_sources`, `allowed_destinations`, `allowed_can`, "positions to private chats only". There, `[field] station` and the Telegram
routes decide what is forwarded. Check the routes before you switch.

## Release under /opt

HOST dry run only. `make-release.sh` on a computer with Node, then on the Pi from the unpacked release:

```bash
sudo ./deployment/raspberry-pi/upgrade.sh
```

It backs up with the installed version, installs beside it, checks health and goes back by itself if the check fails. By hand:

```bash
sudo ./deployment/raspberry-pi/rollback.sh
```

| Limit | Meaning |
|---|---|
| No RSP1B or DM32 choice in `install.sh` and `configure.sh` | the profiles are in the release, but you would edit `/etc/m17link-gateway/vehicle-gateway.toml` by hand |
| Its Python environment does not see system packages | SoapySDR from the system would not be found (from reading the script, not run) |
| Automatic rollback does not restore the database | needed only when a release changes the schema: `rollback.sh --restore-db DIR` |
| `gateway/deploy/uninstall.sh` (Phase 10 gateway) | shares `/opt/m17link-gateway`. From FP2.1 on it refuses while the vehicle gateway is installed. **Older copies delete the vehicle gateway's program files**, and with `--purge` its data |

So the RSP1B gateway stays a checkout installation for now.
