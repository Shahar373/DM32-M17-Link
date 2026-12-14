# systemd units

Unit files: `home_station/deploy/systemd/`. `install.sh` installs them into `/etc/systemd/system/`. An existing unit
file that differs is backed up first. `systemd-analyze verify` passes on all four. Its only complaint in the test
environment was that `/opt/m17link-home/bin/m17link-home` is not installed there.

| Unit | Role | Restart | Watchdog | Memory |
|---|---|---|---|---|
| `m17link-home-receiver.service` | SDR receiver worker (Profile A) | `always`, 5 s → 120 s backoff | 30 s | High 300M / Max 450M |
| `m17link-home.service` | store, ingest, dashboard | `on-failure`, 5 s → 120 s backoff | 30 s | High 200M / Max 300M |
| `m17link-home-backup.service` + `.timer` | daily backup at 03:17 (+ up to 30 min random delay, `Persistent=true`) | — | — | Max 200M |
| `m17link-home.tmpfiles.conf` | `/run/m17link` (0750 m17link) for device lock files | — | — | — |

## Start order and independence

* The station has `After=` (not `Requires=`) on the receiver and on `m17link-gateway.service`. **It starts and serves
  the dashboard without a receiver**, shows "receiver not connected", and picks the receiver up when it appears.
* The receiver is `After=sdrplay.service` with `Wants=` (a weak dependency). It starts without the SDRplay service,
  waits for its device, and reconnects after an unplug. Its process stays up, and the session log records
  `DEVICE_LOST` / `DEVICE_RECONNECTED`.
* `/run/m17link` comes from tmpfiles, not `RuntimeDirectory=`: systemd removes a `RuntimeDirectory` whenever its
  service stops, which would delete the other service's lock file.

## Exit codes

| Code | Meaning | systemd |
|---|---|---|
| 0 | clean stop | — |
| 2 | station configuration error | `RestartPreventExitStatus=2`: no restart loop; `ExecStartPre=check-config` catches it first |
| 75 | receiver device already locked by another process | restarted with backoff, so it recovers when the other owner exits |
| 78 | receiver configuration error | `RestartPreventExitStatus=78` |

`StartLimitIntervalSec=0` with `RestartSteps`/`RestartMaxDelaySec` (systemd ≥ 254: bookworm has 252, trixie has
257) gives an increasing delay instead of a permanent "start limit hit". On systemd 252 these two keys are ignored
with a warning, and the fixed `RestartSec=5` applies.

## Watchdog and readiness

Both services are `Type=notify` and send `READY=1` once they are serving.

* **Receiver:** the heartbeat thread sends `WATCHDOG=1` only while the receive loop keeps coming round. Each step
  moves a deadline 20 s forward (longer while it deliberately waits: opening a source, or a retry delay). A loop
  hung inside a read stops the feed, and systemd restarts the worker after 30 s.
* **Station:** it sends `WATCHDOG=1` every 10 s while its ingest component is not dead. An ingest component that
  keeps failing therefore leads to a restart. A component in backoff does not: the supervisor handles it
  in-process.

## Graceful shutdown

`SIGTERM`: the receiver stops reading IQ, drains the Telegram queue for up to 5 s, writes `SESSION_END` (with the
messages it could not forward), and releases the lock. The station stops the web server and its components, and
closes the database after its last commit. `TimeoutStopSec=20`. After that systemd sends SIGKILL.
The receiver's queued messages are then recorded as `interrupted` at the next start. They are not re-sent.

## Safe configuration reload

```bash
sudo systemctl reload m17link-home
```

This sends `SIGHUP`. The new file is parsed and validated first. If it is invalid, the running configuration stays
and the journal says why ("configuration NOT reloaded"). Applied live: station name and language, retention, disk thresholds, backup `keep`,
watched units, token lifetime. Everything else (bind, port, paths, profile, receiver, gateway, limits) is reported
as "needs a restart" and not applied half-way. The dashboard's admin "Reload configuration" button does
the same. The receiver re-reads its configuration only on restart:

```bash
sudo systemctl restart m17link-home-receiver
```

## Logging

Both services log to the journal (stdout/stderr). Secrets never appear: the components do not log them, and
`diagnostics.sh` passes journal output through `m17link-home diagnostics --redact-stdin` as a second line of defence.
The station also keeps its own event table (Logs page, 30 days by default).

```bash
journalctl -u m17link-home -u m17link-home-receiver -f
```

## Hardening

Both services: `NoNewPrivileges`, an empty capability set, `ProtectSystem=strict`, `ProtectHome`, `PrivateTmp`,
kernel/cgroup/clock protection, `RestrictNamespaces`, `RestrictRealtime`, `RestrictSUIDSGID`, `LockPersonality`,
`SystemCallArchitectures=native`, and `UMask=0027`. They differ in:

* the **station**: `PrivateDevices=yes`, so it cannot open any device node, USB or serial;
  `RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK`;
* the **receiver**: it needs the USB device. `SupplementaryGroups=plugdev` gives it access through the vendor udev
  rule. It runs with `Nice=-2` and `CPUWeight=200`, because IQ processing must not starve.

Neither service runs as root. Neither can gain privileges. Neither has any transmit path.

## Resource limits

`MemoryHigh` throttles before `MemoryMax` kills. `TasksMax=64`, `LimitNOFILE=1024`. Measured on x86-64 over
60 min (PERFORMANCE.md): station ≤ 61 MB, worker 54–272 MB (transient peaks between memory trims). The worker's
`MemoryHigh` has the smaller margin. The limits are **not yet measured on a Pi**. If the 24 h soak shows growth, check `soak.csv` before raising them.
