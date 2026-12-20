# Installing the production Gateway on the Raspberry Pi "oldsdr"

Audience: the operator, at the Pi. **Everything in this file is host-tested only** (`deployment/test-dry-run.sh` under a test root,
HOST). The Gateway has never run on the Pi or with a physical radio. The operator's lab results (LAB-1..LAB-14) belong to the
laboratory scripts, not to this application. Nothing below transmits: every profile starts with `tx_enabled = false`,
Telegram in `mock` mode, location sharing off and autonomy off.

Profiles (shipped in `profiles/`, chosen with `install.sh --profile`):
| Profile | Purpose | Radio |
|---|---|---|
| `oldsdr-sim` | install and exercise the whole Gateway, including the 12 h runner, on the Pi's CPU | simulator, no hardware |
| `oldsdr-hardware` | **clean** opt-in start for the Pluto: receive only, baseline receiver, no per-unit corrections | Pluto, TX off |
| `oldsdr-lab` | the operator's laboratory reference values (ModemReceiver, manual 40 dB, TX correction +3600 Hz of one unit) | Pluto, TX off |

An existing `/etc/m17link-gateway/vehicle-gateway.toml` is **never overwritten**; `--profile` is then ignored with a warning.

## 0. Before you start
```bash
cd ~/m17link-src && git fetch origin && git checkout feature/gateway && git pull --ff-only
sh gateway/deployment/raspberry-pi/inspect.sh        # read-only look at the Pi (other SDR services, ports, USB)
sh gateway/deployment/raspberry-pi/check-deps.sh
```
Stop and read the output if another service already uses the Pluto: the Gateway does not assume exclusive access to SDR
hardware and never stops or reconfigures other services.

## 1. Build the release (on the development machine, or on the Pi)
```bash
sh gateway/deployment/raspberry-pi/make-release.sh --out ~/m17link-dist          # add --wheels for an offline Pi
cd ~/m17link-dist && sha256sum -c m17link-vgw-*.tar.gz.sha256
tar xzf m17link-vgw-*.tar.gz && cd "$(ls -d m17link-vgw-*/ | head -n 1)" && cat RELEASE
```

## 2. Step 1: simulation install (no hardware at all)
```bash
sudo sh ./deployment/raspberry-pi/install.sh --profile oldsdr-sim --start
sh ./deployment/raspberry-pi/status.sh
sudo -u m17gw /opt/m17link-gateway/current/venv/bin/python -m m17link_vgw token create admin --role admin \
     --config /etc/m17link-gateway/vehicle-gateway.toml           # shown once: store it outside Git
```
Open `http://127.0.0.1:8480` (the service listens on localhost only; use an SSH tunnel from another machine).
### The 12 h endurance command (SIMULATION; measures the Gateway software on this host)
The release ships `endurance/` and `deployment/raspberry-pi/run-endurance.sh`. The run is detached (`setsid nohup`, stdin from
`/dev/null`), so closing the SSH session does not stop it; it writes `progress.json` every minute and the `result.json` only at the
end. Each run gets a new evidence directory under `~/m17link-evidence/` that is never reused or deleted; a run that dies leaves
`INTERRUPTED.txt` and keeps all files.
```bash
sh /opt/m17link-gateway/current/deployment/raspberry-pi/run-endurance.sh start --hours 12     # refuses if one is already running
sh /opt/m17link-gateway/current/deployment/raspberry-pi/run-endurance.sh status               # progress, ETA, failed checks
sh /opt/m17link-gateway/current/deployment/raspberry-pi/run-endurance.sh list
```
It starts its own simulator Gateway in a temporary directory (random port, `--autonomy` simulator): it does not touch the
installed service, the radio or the lab scripts. A short dry run first (18 minutes, the shortest the scenario supports; below 0.25 h the script refuses): `... start --hours 0.3`.

## 2a. Isolated installation next to the laboratory checkout (oldsdr)
`~/m17link/DM32-M17-Link` holds the lab scripts and stays untouched: a separate git worktree only adds metadata under that
repository's `.git/worktrees/`, it does not change its working tree or branch.
```bash
git -C ~/m17link/DM32-M17-Link fetch origin feature/gateway
git -C ~/m17link/DM32-M17-Link worktree add --detach ~/m17link-gw/wt origin/feature/gateway
cd ~/m17link-gw/wt && sh gateway/deployment/raspberry-pi/check-deps.sh      # Debian 13 / Python 3.13 / numpy / libiio0
sh gateway/deployment/raspberry-pi/make-release.sh --out ~/m17link-gw/dist  # builds the web app: needs Node on the build machine
cd ~/m17link-gw/dist && sha256sum -c m17link-vgw-*.tar.gz.sha256 && tar xzf m17link-vgw-*.tar.gz
cd m17link-vgw-*/ && sudo sh ./deployment/raspberry-pi/install.sh --profile oldsdr-sim --start
```
Check that the web app is in the release and served: `ls /opt/m17link-gateway/current/web/index.html` and
`curl -s http://127.0.0.1:8480/ | head -n 3` on the Pi. From your computer: `ssh -L 8480:127.0.0.1:8480 oldsdr`, then open
`http://127.0.0.1:8480`. If the Pi has no Node, build the release on another machine and copy the tar.gz and its `.sha256`.

## 3. Step 2: switch to the Pluto, receive only (you are present)
```bash
sudo sh ./deployment/raspberry-pi/stop.sh
sudo cp /etc/m17link-gateway/vehicle-gateway.toml /etc/m17link-gateway/vehicle-gateway.toml.sim.bak
sudo cp ./profiles/oldsdr-hardware.toml /etc/m17link-gateway/vehicle-gateway.toml    # or oldsdr-lab.toml for the lab reference
sudo sed -i 's|^static_dir = .*|static_dir = "/opt/m17link-gateway/current/web"|' /etc/m17link-gateway/vehicle-gateway.toml
sudo sh ./deployment/raspberry-pi/install.sh --with-pluto --yes                       # adds pyadi-iio to this release's venv
sudo -u m17gw /opt/m17link-gateway/current/venv/bin/python -m m17link_vgw check-config --config /etc/m17link-gateway/vehicle-gateway.toml
```
Then follow **docs/hardware/RX_ONLY_CHECKLIST.md** step by step (it ends before any transmission). Collect evidence with
`sh ./deployment/raspberry-pi/collect-evidence.sh` and attach `docs/hardware/OPERATOR_EVIDENCE.md`'s items.

## 4. What this installation does not do
- It does not enable transmission. PL-15 (first supervised TX into a dummy load) is a separate, deliberate edit of
  `radio.tx_enabled` plus an administrator's arm at run time. Physical unattended transmission is refused in code.
- It does not change network settings, start Telegram live mode, or touch other SDR services.
- Telegram live needs `telegram.token_file` (chmod 600, outside Git) and your explicit `mode = "live"`; use the mock first (PL-14).

## 5. Roll back / remove
```bash
sudo sh ./deployment/raspberry-pi/rollback.sh        # previous release
sudo sh ./deployment/raspberry-pi/uninstall.sh       # keeps data; --purge --yes removes it (asks)
```
