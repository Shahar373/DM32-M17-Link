# Known issues and limitations

## Not yet verified on real hardware

* **No Raspberry Pi run.** Everything ran on x86-64 in a container. No ARM64 cross-build or emulation either.
  The first install on the Pi is the first ARM run (HANDOFF.md has a checklist).
* **No SDR, DM32 or USB device was connected.** The receiver worker was exercised with the SYNTHETIC IQ source, the
  simulated receiver and fake sysfs trees. SDRconnect headless and SoapySDRPlay3 on the Pi 5 are untested here.
* The SDRconnect headless default port on Linux was not verified (SDRplay's example uses 5454).
* Running SDRconnect and `sdrplay_apiService` on the same RSP is expected to conflict. This is not verified.
* Memory limits in the units (`MemoryMax` 300M / 450M) are based on x86-64 measurements, not on the Pi.
* systemd < 254 (bookworm has 252) ignores `RestartSteps`/`RestartMaxDelaySec` with a warning. The fixed 5 s
  restart delay then applies.

## Behaviour

* **Interrupted messages are not re-sent.** If the receiver is killed or loses power while messages wait for
  Telegram, they become `interrupted`. This is deliberate (no duplicates), but they reach Telegram only if someone
  forwards them by hand. The dashboard lists them under Telegram → "Needs attention".
* **Profile B duplicates are the gateway's.** After a gateway restart, a Telegram send that was in flight is queued
  again by the gateway, so it may arrive twice (INTEGRATION_REQUESTS IR-1).
* **Gateway paging** relies on a +1 ms workaround (IR-4). A burst of more than 500 messages in the same millisecond,
  or more than 200 pages between two polls, would show a "may be missing" warning event.
* **Disk full:** the station stops writing anything but messages at `critical_pct`. If the disk is completely full,
  new messages wait in the receiver's session log on the same disk. If that write also fails, the receiver reports
  it (its own behaviour). Use a separate data disk or keep the default thresholds.
* The **600 mA USB mode** of a Pi 5 on a weak supply is not detected. Throttling and under-voltage flags are shown
  when the firmware exposes them.
* Session logs in `/var/lib/m17link-home/sessions` are not pruned by the station. They are small (text), but on a
  busy channel, clean them up yearly or add a cron job (only for sessions with `SESSION_END` whose messages show
  in the dashboard).
* Coverage is 72% of `m17link_home` lines. The receiver worker shows 20%, because the tests run it as a subprocess
  and subprocess coverage was not collected. Its behaviour is covered by `test_hs_worker.py` (lock exit 75, SIGTERM,
  SIGKILL → interrupted, exit 78, Telegram off).

## Dashboard

* Screenshots are 256-colour PNGs: colours can differ slightly from the browser.
* The dashboard is HTTP only. Use loopback, an SSH tunnel, or Tailscale Serve (HTTPS) (TAILSCALE.md).
* The station location column (`m17link.location.v1`) is a disabled placeholder until Session 2's station map is
  merged (IR-8).
* The language and theme are per browser (localStorage), not per user token.

## Fixed during this phase (for the record)

These were found by the tests, the demo and the screenshots, and fixed:

* exactly-once ingest across restarts (offsets in the same transaction);
* session order by the first event, not the name;
* duplicate window by message time, not wall-clock time;
* a single warning per interrupted session;
* heartbeat redaction;
* tokens inside URLs redacted;
* the disk-full event logged before read-only mode;
* gateway paging at a millisecond boundary;
* installer: pruning with a single release, two installs in one second, recursive `chown` that would have taken the
  operator's token files away from the service user on upgrade;
* restore no longer stops the receiver;
* demo `--seconds` timer delaying Ctrl+C;
* a revoked token's open WebSocket now closes within about 5 s (it used to stay open until expiry);
* the Telegram page labelled its configuration check "Station health";
* receiver worker memory: RSS rose to a ~297 MB plateau because glibc kept memory freed by the receive path; it is
  now trimmed every 60 s (PERFORMANCE.md, runs 1 and 2);
* the receiver's systemd watchdog was fed whenever the state was "receiving", so a hung receive loop was never
  restarted; it now needs a loop that keeps progressing;
* backups: two backups with the same tag in the same second collided (an upgrade then stopped, safely); tags with
  a hyphen (`pre-upgrade`) were left out of the backup list and rotation; a tag was not restricted to a file-name
  part.
