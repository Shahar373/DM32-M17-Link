> **Superseded (Phase 16).** Historical hand-off. Current: [docs/phase16/HANDOFF.md](../phase16/HANDOFF.md).

<!-- SPDX-License-Identifier: MIT -->
# Phase 12 handoff (for review by another assistant)

Branch `claude/eloquent-meitner-ukhjdw`, draft PR #2 (not merged). Everything below is receive only.

## What exists
- `sdr/m17link_sdr/`: the receiver.
  - `sources.py`: SdrConnectSource (WebSocket API 1.0.3, binary type 2 = S16 IQ), SoapySource (RX only), FileSource
    (SigMF; the label comes from metadata) and SyntheticSource. A requested physical device never falls back to a
    simulated one.
  - `decoder.py`: wraps `libm17link`'s IqReceiver; assembles SMS (`05 | UTF-8 | 00`), VD RAW (`00 D1 ...`) and VD
    in Codec 2 1600 stream data bytes 8-15; rejects encrypted LSFs, bad UTF-8 and malformed packets; deduplicates;
    counts every stage.
  - `bridge.py` / `telegram.py`: the Telegram policy (LIVE only, allow-listed source callsigns, one private chat,
    bounded queue with retry, no silent loss) and the Bot API client.
  - `runner.py`, `session.py`, `cli.py`: status machine, logs, commands (check, devices, setup, telegram-test,
    offline-test, run, campaign, dataset, bench).
  - `recorder.py`: bounded SigMF ci16 recording (600 s, 2 GB, never overwrites).
- `sdr/windows/*.bat`: operator launchers; `tools/scripts/package_windows.sh` puts them into the Windows package.
- `studio/m17link_studio/sdr_monitor_view.py`: Studio tab; never forwards to Telegram.
- `plugins/onair/src/m17link_onair.c`: VD display using the firmware's `m17l_vd.c`.

## Evidence
- tests/sdr (55 tests, `-W error`), tests/integration/test_sdr_monitor_studio.py, the OnAir host test (35 checks).
- Windows CI job `windows-validation`: TEST_OFFLINE.bat, CHECK_SDR.bat, tests/sdr against the package DLL, dataset
  make/check, bench. Artifacts: sdr_offline.txt, sdr_check.json, sdr_dataset.txt, sdr_bench_windows.json.
- Decoder limits measured on SYNTHETIC IQ only: DECODER_VALIDATION.md. Speed: PERFORMANCE_REPORT.md.

## Not verified
- No real SDRconnect, RSP1A, RSP1B, Pluto, SoapySDR binding or Telegram server has been used (LIVE_SDR_UNVERIFIED).
- The SDRconnect stand-in is written from the API document; real behaviour (rates, drops, property names) may differ.

## Questions worth a second opinion
1. Is the SDRconnect IQ framing (2-byte type then interleaved S16 I/Q, centred on the LO) right for version 1.0.3
   and later?
2. Should the receiver restore SDRconnect's rate and centre frequency on exit when `control = true`?
3. Is a 600 s dedup window right for repeated VD messages in a field test with repeated TEST numbers?
4. The ±7.5 kHz CFO pull-in limit at 250 kS/s: enough for an uncorrected RSP1A / RSP1B and a DM32?
