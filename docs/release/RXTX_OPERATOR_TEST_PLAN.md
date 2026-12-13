# RX+TX operator test plan (`m17link-daily`, `m17link-experimental`, this DM-32UV)

For the operator's radio only:
- DM-32UV, DM32.NRF.01.049;
- RF section Revision A;
- program flash `C8 40 14`, data flash `85 20 18`;
- CH340 cable.

The licensed operator does every step in person.

**Phase 6:** the first physical candidate is `m17link-daily` (RX+TX, native Codec 2 1600, standalone apps) installed
and first run with **runtime TX inhibit on**. The NRF-049 identification, backup and recovery procedure below is
unchanged. There is no RX-only primary image any more; Alpha 0.2's `daily-rx-only-novoice` stays available as the
historical reference.

**Phase 7 (first operational candidate):** the same `m17link-daily`, built locally with
`firmware/scripts/wsl_build_kit.sh --commit <tested commit>` ([WSL_BUILD.md](../development/WSL_BUILD.md)). The
image's SHA-256 must equal the one in [TEST_REPORT.md](../development/TEST_REPORT.md) for that commit. The Band scope
is in the image but **off at every power-on**. **C1a, the codec bench without RF, is the first measurement after the
receive-only start (R2)**, and `tools/diagnostics/c1a_report.py` turns its readings into the report. Physical
transmission (T steps, C6) needs its own authorization, a dummy load and an isolated lab.

> **Firmware capability and permission to operate hardware are separate matters.** That an image can transmit does
> not authorize any transmission. A successful build, host test or preflight says nothing about safe or correct RF
> behaviour. No automation, CI job or AI agent flashes, keys or changes the radio.

The order is fixed:
1. offline checks;
2. install (approval);
3. **reception only**;
4. then, under separate approvals, transmission **into a dummy load in an isolated lab**;
5. only after that, on air on the operator's licensed frequencies.

## Rules

- Everything in [OPERATOR_VALIDATION.md](OPERATOR_VALIDATION.md) "Rules" applies.
- Every **[APPROVAL]** and **[TX APPROVAL]** step starts only after the operator writes in the session log:
  "I approve <step> on <radio serial>, <date, time>". A TX approval covers one T step, not the next.
- Stop at the first unexpected result.
- Record only what was observed. Never transmit on a third-party or unlicensed frequency.
- The images link c2fx, whose Codec 2 table licence is unresolved. **Build them yourself** (below) and do not share the
  binary. CI builds and checks them but publishes no binary.
- Backups and recovery are DM32-Trunking's procedure, unchanged:
  - [RECOVERY.md](../hardware/RECOVERY.md);
  - the two backups in `C:\dm32\backup`, verify only;
  - the calibration page at 0x0B3000 is never written.

## Equipment for the T steps

| Item | Requirement |
|---|---|
| Dummy load | 50 Ω, rated above the radio's highest power on both bands, on the antenna port with a proper adapter |
| Attenuation to the SDR | ≥ 40 dB between the radio and the RSP1B or PLUTO input. Positive control first, as in DM32-Trunking's `RF_MONITOR_PLAN.md` |
| Lab | isolated or shielded. No antenna on the radio |
| Frequencies | the operator's licensed amateur frequencies only, inside the radio's hardware band limits |
| Power | the lowest power setting for every T step unless a step says otherwise |

## R0 — build and check on the PC (no radio)

| Step | Action | Expected |
|---|---|---|
| 0.1 | On Linux or WSL, at the commit to test: `firmware/scripts/fetch_radiofoundry.sh && firmware/scripts/fetch_toolchain.sh && firmware/scripts/build_profiles.sh m17link-daily` | `m17link-daily: RX+TX image, TX guard linked, no RAM-stub entry: OK`, the KISS line OK, and a SHA-256 |
| 0.2 | `python tools/preflight/m17link_preflight.py --rxtx --firmware firmware/_work/pr/build/m17link-m17link-daily` with the backup and stock paths | `RESULT: GO`. The `licence` WARN (c2fx linked, local build only) is expected |
| 0.3 | HW0 and HW1 of OPERATOR_VALIDATION.md (read-only identification, verify the backups) | as written there |

## R1 — **[APPROVAL]** install `m17link-daily`

As HW2 of OPERATOR_VALIDATION.md, with the image from R0:
1. merge the codec from your stock file;
2. `preflight --rxtx --merged …`;
3. write with `dm32-stubtool.py` (boot-ROM route, `--slow-cable`);
4. read back.

**Before switching the radio on with the new image, fit the dummy load** (the antenna stays off for all of R and T).

## R2 — first boot, TX inhibit on

| Step | Action | Acceptance |
|---|---|---|
| 2.1 | Switch on | home screen within about 5 s, no reset loop |
| 2.2 | **On the keypad**: switch TX inhibit **on** (Settings) | the status shows TX inhibited |
| 2.3 | `rfoundry_debug.py --port COM4 version`, `diag` | revision `56417e3e`; `flash 852018`, `cal factory`, `rf A`. Stop if any differs |
| 2.4 | `rfoundry_debug.py --port COM4 view --section m17link` | `m17link.tx_guard=1`, `m17link.remote_tx=0`, `m17link.rx_only=0` |
| 2.5 | Tools > M17 host link | "Remote TX: Off" is the first row |

## R3 — reception (TX inhibit stays on)

Run HW5–HW9 of OPERATOR_VALIDATION.md on this image:
- FM, DMR, airband and broadcast RX;
- M17 RX to the host;
- host-link modes;
- SDR and OnAir;
- endurance.

Also note `diag` heap and stack lines and the watchdog's longest gap after 30 minutes.

## R4 — guard checks with nothing able to key (TX inhibit on, SDR watching)

From the PC on the cable try each host path and confirm it is refused:
- `rigctl` `T 1`;
- Web Control PTT;
- `rfoundry_debug.py` PTT and key injection;
- a KISS TX frame;
- a DMR IP Gateway packet;
- a Debug Link SMS;
- a debug-link register write;
- turning TX inhibit off over the network.

Acceptance:
- every path is refused;
- the `m17link.remote_*` refusal counters rise;
- TX inhibit stays on;
- the SDR shows no carrier.

Then grant Remote TX from the keypad, check `remote_tx=1`, wait 10 minutes without remote use and check that it reads
0 again.

## T1 — **[TX APPROVAL]** local FM PTT into the dummy load

1. Turn TX inhibit off on the keypad. Use an FM simplex channel on a licensed frequency, at low power.
2. Press PTT for 3 s, three times.
3. Record with the SDR:
   - carrier frequency error;
   - deviation with a 1 kHz tone into the mic;
   - occupied bandwidth;
   - anything outside the channel.
4. Set a 10 s TX time-out on the channel and hold PTT: the radio must stop transmitting at the time-out.
5. Switch TX inhibit back on.

## T2 — **[TX APPROVAL]** refusals that must hold

All with the SDR watching:
- PTT on a frequency outside the hardware band limits;
- PTT on an airband channel;
- PTT on a broadcast-FM channel;
- PTT with TX inhibit on.

Acceptance: refused on the screen, **no carrier**. Busy-channel lockout: only if a lab signal source on the licensed
frequency is available inside the isolated setup.

## T3 — **[TX APPROVAL]** DMR Tier II simplex into the dummy load

1. Low power, local PTT for a short over.
2. Then one DMR SMS from the radio's menu.
3. Record the burst timing and whether the SDR's DMR decoder (or a second radio, receive only, inside the lab) decodes
   the ID and the SMS.

Repeater, IP Gateway and network-originated DMR traffic come only after T6, on repeaters the operator is authorized
to use.

## T4 — **[TX APPROVAL]** M17 3200 voice and packet, local, into the dummy load

1. Local PTT on an M17 channel with the callsign set.
2. Decode the capture with `m17link-analyze` and Studio, recording:
   - LSF;
   - callsign;
   - frame count;
   - BER from the analyzer;
   - deviation;
   - occupied bandwidth (RRC approximation cost, ROADMAP H1).
3. Then send one M17 SMS packet from the radio.

## T5 — **[TX APPROVAL]** host-originated M17 over KISS, into the dummy load

1. With Remote TX **off**: a KISS TX frame is refused and no carrier appears.
2. Grant Remote TX on the keypad, then answer "Host TX?" Yes on the keypad.
3. Send one packet, one data stream, and a short voice+data stream (host-encoded 1600) from the PC.
4. Decode all three with the analyzer.
5. Turn TX inhibit on from the keypad: Remote TX must drop to Off.

## T6 — **[TX APPROVAL]** host-originated DMR (IP Gateway, rigctl) into the dummy load

Same pattern as T5:
1. refused without Remote TX;
2. one short over each with it;
3. Remote TX lapses after 10 minutes unused.

## T7 — on air (separate approval, later)

- FM and DMR repeaters, M17 on a licensed channel, KISS between two stations: only after T1–T6 pass.
- Only on frequencies and repeaters the operator is licensed and authorized to use.

## Codec timing C1–C6 (both primary images since Phase 6)

On `m17link-daily` after R0–R4 (the same steps hold for `m17link-experimental`, installed as R1 with its own
**[APPROVAL]**). C1a needs no RF and is the first thing to run once R2 passes. Background and
pass conditions: [CODEC2_NATIVE_RESEARCH.md](../development/CODEC2_NATIVE_RESEARCH.md) sections 8 and 10. The figures
there are estimates (≈ 16.5 ms peak per 20 ms half); these steps are the measurement. C1–C5 are receive-only; C6 is a
T step. Read every value with `tools/rfoundry_debug.py` (the RadioFoundry debug link over the CH340 cable) and write
it down as read, with the image's SHA-256.

| Step | Action | Record | Pass |
|---|---|---|---|
| C0 | Select an M17 channel on a licensed frequency, receive only, TX inhibit on. `rfoundry_debug.py view --section S` for S = `m17link`, `tasks`, `watchdog`, `m17` | the starting values | `m17link.c1600=1`, `c1600_late=0` |
| C1a | **No RF needed.** `rfoundry_debug.py m17 bench` (runs on the audio task for a few seconds; the radio keeps receiving) | `c2.dec_cycles`, `c2.dec_mean` (3200) and `c2.c1600_dec_cycles`, `c2.c1600_dec_mean`, `c2.c1600_enc_cycles`, `c2.c1600_enc_mean`, `c2.c1600_dec_crc`; `c2.loop_cycles` to convert cycles to time | `c2.c1600_dec_crc=0xdf13a4ab`, the host tests' value (a different value means the radio decodes differently from the PC: stop and report); 1600 decode peak per half below 20 ms with the margin agreed beforehand |
| C1b | Receive real M17 1600 voice+data from a second station or an SDR transmitter feeding the radio through attenuation (that transmitter's own licence and approvals apply), for 10 min; then 3200 | `m17link.c1600_dec_us_avg`, `c1600_dec_us_peak`, `c1600_late`, `c1600_rx_frames`, `c1600_rx_lost` | peak < 20,000 µs with margin; `c1600_late` stays 0 |
| C2 | During C1b: section `tasks` | audio task stack free, every task's free | audio ≥ 1 KB of 6,144 B (stack check predicts 1,620 B) |
| C3 | During C1b: section `tasks` | `heap_min_free` | above 2,048 B and unchanged from C0 |
| C4 | During C1b, with the KISS host link active and receiving packets: sections `watchdog`, `m17`, `m17link` | `max_gap_ms`, under/overruns, `ring_drops`, `host_dropped_frames`, `stream_underruns` | no watchdog reset; no KISS loss beyond C0's baseline; UI responsive |
| C5 | Listen: the same 1600 transmission on the radio's speaker and decoded on the PC (`libcodec2` through the SDK) | the operator's judgement, in words | equal or close |
| C6 | **[TX APPROVAL]**, dummy load, SDR behind ≥ 40 dB: set "My voice codec: 1600+data", PTT 30 s, speak | `c1600_enc_us_avg`, `c1600_enc_us_peak`, `c1600_late`, `c1600_tx_frames`; decode the SDR capture on the PC and listen | encode peak per half well under 20 ms together with the modulator; `c1600_late=0`; intelligible on the PC |

**Report (Phase 7):** save what `rfoundry_debug.py` printed for C1a and the C2–C4 views, as text, into files. Then:

```bash
python tools/diagnostics/c1a_report.py bench.txt tasks.txt health.jsonl --sha256 <the image's SHA-256> -o c1a_report.md
```

It writes one page with PASS, FAIL or INCOMPLETE for each value: codec time per 20 ms half (converted at 84 MHz,
RadioFoundry's `hal_cycles` rate), the CRC, deadline misses, audio stack, every task's stack, least heap, watchdog
gap, under/overruns and the queue high-water marks. Exit code 0 means C1a passed, 1 means stop and report, and 2
means values are missing. The tool measures nothing: its page is only as true as the values it was given.

Stop at the first failure and report the values. If C1 fails, keep 1600 off the radio ("My voice codec" stays 3200)
and use the host-assisted voice+data mode over KISS, which is unchanged; the decision on the image is made from the
measured values, not from estimates.

## Standalone apps A1–A4 (Phase 6, after R3)

Receive-only, TX inhibit stays on. Background: [STANDALONE_APPS.md](../architecture/STANDALONE_APPS.md).

| Step | Action | Pass |
|---|---|---|
| A1 | Tools > M17 host link: open Messages, Link test, Radio health (and Band scope on experimental) | each screen opens and returns; no reset |
| A2 | Radio health and `rfoundry_debug.py view --section m17link`: compare with `python -m m17link.health --radio http://<radio IP>` on the PC (HTTP, read-only) | values agree; values the radio lacks show "-" |
| A3 | Receive a text message sent as M17 1600 voice+data from a second, separately licensed station (or an SDR transmitter through attenuation, under its own approvals) | appears in the inbox with the right sender; unread count and toast |
| A4 | Band scope (experimental only), VFO, a band the operator may receive | sweeps and stops; refuses during RX, scan and dual watch; never keys |

Sending a message, a receipt or a link-test echo is transmission: each is a **[TX APPROVAL]** step into the dummy
load, after T4, with the same rules as C6. The link-test responder asks on the radio before it may key.
**Status of this plan: no step has been run.** No M17Link image has been on the radio yet.
