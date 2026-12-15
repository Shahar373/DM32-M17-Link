# Phase 16 hardware checklist (for the operator)

Phase 16 was software-only. These are the checks that need the real equipment, in a sensible order. Record each
result with the "Hardware validation result" issue form; the row IDs are those of
[HARDWARE_VALIDATION_MATRIX.md](../release/HARDWARE_VALIDATION_MATRIX.md).

**Safety for every step:** a dummy load or the radio's lowest power for any TX step; only your own callsign;
receive-only where the step says so; recovery procedure at hand ([RECOVERY.md](../hardware/RECOVERY.md)). Build the
image yourself from `develop` with `firmware/lean/build_lean.sh --twice <profile>` and compare the SHA-256 with the
record before flashing.

## A. Lean profile on the DM32 (≈ 1 hour)

1. Flash `m17link-lean`. Check the identity screen shows the build identity and your callsign. (HW-F3)
2. Power-cycle three times. After each: Messages → Settings → location sharing must be **OFF**. (HW-F5)
3. With no GPS fix (indoors), open Stations: no position of yours may show as current. Type a manual position if
   the menu offers it, enable sharing, send one location: the SDR must **not** receive a position from it. (HW-F7)
4. The sign fix (HW-F6) needs a position between −1° and 0°, which a GPS fix in Israel cannot give. Mark HW-F6
   BLOCKED unless another radio sends such a position, or a GNSS simulator is available; the host unit test covers
   it meanwhile.
5. Send one broadcast SMS (Hebrew text) into the dummy load; the RSP1A + SDRconnect + `m17link_sdr run` path must
   receive it once. (HW-F3)
6. FM VHF and UHF receive, broadcast FM receive, airband AM receive: each opens and plays. DMR: emergency menu
   present. Trigger nothing on air. (HW-F8)
7. UI stress: write a 200-character Hebrew message, open every Messages screen, then read
   `view --section tasks` over the debug link; record each task's high-water mark. No crash report may appear.
   (HW-F9, K3, K4)

## B. Location from radio to map (≈ 30 min)

1. On the SDR PC: `[location] decode = true`, `station_id = sdr-home`, `jsonl = ...`; run `m17link_sdr run`.
2. Enable sharing on the radio (it is off after the reboot), send one location with a GPS fix.
3. The session log must show one `LOCATION` with `location_v1`; feed the JSONL to the Station Map
   (`allowed_sources` must include `sdr-home`). The position must be within a few metres of the radio. (HW-S3)
4. Start a second `m17link_sdr run` on the same device: it must stop with `DEVICE_BUSY`. (HW-S4)

## C. Raspberry Pi (≈ half a day, mostly waiting)

1. Install the Home Station (`docs/home-station/RASPBERRY_PI_INSTALL.md`), Station Map and gateway in simulation.
2. Run `tools/phase16/pi_endurance_24h.sh` and keep the output folder. (HW-P4)
3. Open the Home Station, follow "Open the Station Map", check the link back. (HW-P5)
4. Make a backup, restore it, compare message and position counts. (HW-P6)
5. Pull the power during ingest; after restart there must be no loss and no duplicate. (HW-P7)
6. Gateway with the radio, receive-only first (HW-P2); then your own private Telegram bot, one message (HW-P3).

## D. Two radios (when a second DM32 is available)

1. One VD text with a receipt request: DELIVERED on the sender. (HW-F10)
2. lean-net: gateway and Studio both polling `/status` at once. (HW-F4)
