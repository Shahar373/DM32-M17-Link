# RC2.3 Phase C4B: production return telemetry, Gateway → field handheld

Branch `integration/rc23-gateway-c4b`, based on C4 `ad56e88`. This phase connects the C4 report builder to the Gateway's
production transmit path, for the SDR and DM32 backends, and to the firmware's production receive path. It is **OFF by
default**. Physical I/O was replaced by test doubles throughout: nothing was transmitted, flashed or deployed. Labels:
HOST (unit tests, firmware code as a host process), SIMULATION (controlled clock, firmware simulator), SYNTHETIC (generated
IQ). Hardware and RF: **NOT VERIFIED**.

The GWS1 layout, VD type 10 (provisional, this project only) and the golden vectors are unchanged. EXT_ID is C5, an external
GNSS receiver is C6, and there is no persistent firmware configuration.

## 1. Production path

```
measurements → ReturnTelemetry.step()                        gateway/vgw/m17link_vgw/returntel.py
  → RadioScheduler.submit(TxFrame "telemetry", prio 9)       radio/scheduler.py
  → listen before talk → TxGate.check → frame checks → prepare() rebuilds the bytes from current measurements
  → backend.transmit(frame)
```

| Backend | From `transmit` to the handoff boundary | Evidence reported |
|---|---|---|
| SDR (`PlutoBackend`, `SplitSdrBackend`) | `M17Modulator.frame_baseband` → `vd_raw` / `telemetry_vd` → `iq()` → the device's `tx()` IQ buffer | `iq_sent` |
| DM32 KISS (`Dm32SerialBackend`) | `RadioAdapter.compose_vd_and_submit` → `HostMessenger.compose_vd` / `_send_vd` → KISS port 1 frame on the serial transport → radio `m17_tnc.c tx_packet` / `tx_allowed` → `m17link_port.c hal_tx_packet` → packet encoder | `radio_reported` |

The DM32 path lacked one primitive: sending a ready VD message. `compose_vd` adds it, using the existing outbox, arming and
result handling. It asks for no receipt and is never repeated. The frame carries the CAN that the radio reports, because the
firmware refuses any other. A report the radio has not taken is cancelled, so it cannot go out late.

Both backends check the message again (`telemetry_vd`): D1, DT1 or GWS1 only, exact length, CRC, flags 0, one station,
never broadcast.

**Authorization is unchanged.** Enabling the service authorizes nothing. `radio.tx_enabled`, the armed gate, inhibit, device
readiness, the radio operator's "Host TX?" and the clear-channel check all still apply. Automatic reports do not count as
operator activity (`TxGate.note_tx(activity=False)`), so they never keep an arming alive. On real radios they therefore
stop `arm_timeout_s` (600 s) after the last operator traffic. Unattended physical transmission is still not authorized.

## 2. Scheduling, timing and budget

```toml
[telemetry.return_tx]
enabled = false
status_interval_s = 120      # GWS1, 240 at most
position_interval_s = 600    # D1, only with a configured position
device_interval_s = 600      # DT1
change_min_interval_s = 30
max_per_hour = 60            # a further limit inside the shared budget
```

* The destination is the one `[field]` station. No broadcast, ACK request or retry.
* At most one report per kind is pending, and one is in the scheduler. "Pending" means "this kind is due". The bytes are built
  right before the backend, so congestion produces neither old measurements nor a burst.
* A report waits while anything else is queued, on air, owed (a receipt to send) or expected (a receipt to receive), while
  the channel is busy, and while the radio's operator talks.
* A new destination or configuration drops what is pending or queued. After a restart the last sends are read from
  `tx_log`, so a restart loop does not transmit faster.
* Changes within 30 s are merged. One that reverted before it was sent is dropped. Change reports may use only what the
  periodic ones leave (18/h), so a flapping status cannot starve them.

**Why 120 s and not 300 s.** The handheld shows GWS1 as stale when reception age plus measurement age exceeds 300 s. The
Internet probe runs every 30 s, so a measurement is up to about 36 s old when it is sent.

| Interval | No loss: oldest before the next | Delay tolerated | One report lost | Delay tolerated |
|---|---|---|---|---|
| 300 s | 336 s | none: goes stale while healthy | 636 s | none |
| 120 s | 156 s | 144 s | 276 s | 24 s |

`test_the_300_second_boundary` checks this. A measurement older than 90 s is sent as unknown, never as current.

**Budget.** Nominal use is 42 transmissions/h (30 GWS1 + 6 D1 + 6 DT1), 35 % of the shared 120, and under 3 % of the 360 s of
airtime. Reports are in the shared budget and leave the 10 % urgent reserve untouched (they stop at 108/h, like normal
messages).

## 3. Handheld receive path

Executed as a host process from the real sources (`tools/rc23/fw_rx.py`, `fw_rx_harness.c`), without the simulator's
injection command:

```
air_softmodem.c → air_framer.c → m17_air.c give_packet() (CRC, CAN) → m17l_rf_apps_rx_packet() → m17l_apps.c ring,
m17l_apps_poll() → m17l_rtel_rx() → m17l_rtel_snapshot(), the call the Peer page draws from
```

No dispatch hook was missing. Running the real receiver did find **one defect, now fixed for this profile**.

### 3.1 Defect: packets lost to a false end marker (overlay 1699)

A one-frame packet is delivered when its end marker arrives, within ±3 ms. If the payload's last two symbols are both +3, they
and the start of the marker read as an end word two symbols early. `m17_air.c` then discarded the packet, although the real
marker followed. The loss depends only on the bytes, so it happens at any signal strength.

| Gateway-shaped reports, perfect channel | Lost before | Lost after |
|---|---|---|
| DT1 | 63 of 400 (15.8 %) | 0 of 400 |
| D1 | 0 of 400 | 0 of 400 |
| GWS1 | 0 of 400 | not repeated (no loss before) |

With the fix, a false marker no longer ends the packet. The time window and the CRC still decide.
`firmware/overlays/1699-m17link-rc23-packet-end.patch` applies it only with `CONFIG_M17LINK_RC23_GWS1`; without the switch
the preprocessed `m17_air.c` is identical. Its test fails without the fix, and the existing strict end-marker test still passes.

**Other profiles:** at C4B every other profile, FP1 included, kept the defect, for text messages too; a retry that repeats the
same bytes failed the same way. [PHASE_C4C.md](PHASE_C4C.md) removes it from every M17 packet profile in the source. FP1's
published binary is unchanged and still has it. The SDR Gateway's own decoder does not accept an end word early (both
receivers: 0 of 150 DT1 lost, SYNTHETIC). Reporting it upstream is an owner decision.

### 3.2 Receiver rules added (`m17l_rtel.c`, no wire change)

* An exact repeat (id and CRC) is a duplicate at any age, so it never refreshes stale information.
* GWS1 with a lower id or an earlier boot epoch (mod 16) is refused as delayed, unless nothing was accepted for 15 min.
* D1 and DT1 slightly behind the last id (1-16) within 15 min are refused as delayed. A larger step back is a restarted
  sender.
* A typed-in Gateway position (D1 "other", no fix age) goes stale 15 min after reception.

The C3 reception side also changed: a DT1 now stores the level it was itself received at. Without that, the return DT1 had
no RSSI for a handheld that sent only DT1.

## 4. Counters

`GET /api/v1/diagnostics` → `return_telemetry.counters`: `generated`, `queued`, `handed_off`, `deferred_busy`,
`deferred_budget`, `deferred_gate`, `dropped_stale`, `dropped_reconfigured`, `backend_failure`, `unsupported`, `coalesced`,
`build_error`. A deferral is counted once per report and class. `handed_off` means the backend accepted the report. It
does **not** mean that the handheld received it.

## 5. Validation

| Check | Result |
|---|---|
| `gateway/tests/integration/test_rc23_c4b.py` | 29 passed; the firmware tests repeated 16 more times, all passed |
| Gateway unit and affected integration suites, `tests/gateway` | passed (1 skipped) |
| C units | 32 of 32; GWS1 receiver 506 checks with the switch, 123 without |
| Firmware simulator `run-m17l-rc23gw` | 17 English scenes, 5 Hebrew renders, packet receiver test |

The four tests that run firmware code need the RadioFoundry tree. **CI has none and skips them**, with the reason. The packet
receiver test in the simulator target does run wherever that target runs.

**Endurance** (24 h on a controlled clock, seed 23; 19 Gateway processes with boot epoch wrap, 5 % loss, duplicates, delayed
copies, busy channel, PTT, radio outage, heavy traffic, Internet flapping, 30 min out of range): 1563 transmissions, of which
971 reports and 592 messages; at most 108/h in total and 54 reports/h; 0 failures. In 1104 checks during healthy periods the
handheld never showed a false stale or disconnected status. While out of range it always showed stale. The channel in this
test is a packet-level model, not the soft modem.

## 6. Resources (`m17link-rc23-c4`, built only, never flashed)

| | Used | Available | Free | Change from `ad56e88` |
|---|---|---|---|---|
| Flash | 752,128 B (83.47 %) | 901,120 B | 148,992 B | +52 B |
| RAM | 179,984 B (85.12 %) | 211,456 B | 31,472 B | −8 B |

Zero warnings. Stack use of every task is identical to C4 and the stack gate passes. The least free is `prvIdleTask`, 120 B.
No floor was lowered and no stack was enlarged.

## 7. Limitations

**Software**

* Reports are neither encrypted nor authenticated. Anyone can forge one with the Gateway's callsign. A recorded
  GWS1 can be replayed after 15 min of silence. An old D1 or DT1 whose id is more than 16 back looks like a restarted sender
  and is accepted.
* A Gateway that loses its database may be refused as delayed for up to 15 min.
* The handheld keeps reports in RAM. After its restart GWS1 returns within 120 s, D1 and DT1 within 600 s. A new destination
  can also wait up to 600 s for D1 and DT1.
* The DM32 does not say which packet a level belongs to, and an SDR level is not in dBm. Both stay unknown where there is no
  measurement (DM32: C5).
* A GNSS position sent every 600 s would be stale after 120 s, so C6 needs a shorter D1 interval.
* A report already on air (0.2-0.3 s) can delay a receipt by that much.
* `now_ms` wraps after 49.7 days without a restart.

**Hardware, not verified:** RF transmission and reception, the modem chip's driver below `air_framer.c`, real PTT and "Host
TX?" timing, serial cable faults, and actual range and loss.

## 8. Readiness for C5

Ready in software. C5 (RX_META `EXT_ID`) can fill the DM32 RSSI that DT1 already carries, without changing the scheduler or
the return path. Owner decisions that remain: the end-marker fix for other profiles (3.1), and a supervised first
transmission on hardware.

## Reproduce

```bash
python -m pytest -q gateway/tests/integration/test_rc23_c4b.py      # M17LINK_FW_TREE=<tree> for the firmware tests
firmware/scripts/build_profiles.sh m17link-rc23-c4
make -C firmware/_work/pr/tests/host run-m17l-rc23gw
```
