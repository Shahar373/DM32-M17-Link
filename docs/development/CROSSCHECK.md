# Independent cross-check (separate process)

**Status: HOST_VERIFIED / SIMULATION_VERIFIED (2026-12-12).** All four checks pass against SP5WWP's tools at the
commits below:

```
A ours->theirs: PASS  (their decoder: 8/8 payloads match, callsigns ('@ALL', 'N0CALL'))
B theirs->ours: PASS  (our decoder: LSF N0CALL->@ALL, 8/8 payloads match)
C theirs->ours (packet, analyzer, baseband+IQ): PASS  (our analyzer: baseband match, IQ (+25 kHz, noise) match)
D ours->theirs (packet): PASS  (their packet decoder: text 'shalom from M17Link', 2 CRC match lines, callsigns found)
SIMULATION only: synthetic symbols and baseband, no RF, no hardware.
```

This sits beside the official m17-conformance suite (969 pass, 0 fail). It covers stream mode (LSF, LICH,
payloads) at symbol level both ways, and packet mode both ways, including the recording analyzer at baseband and at
IQ level (C, Phase 3). Voice frames are not cross-checked with this harness yet.

## What is compared

| Check | Direction | Pass condition |
|---|---|---|
| A | our `m17link gen --mode stream` symbols → SP5WWP `m17-decoder-sym -c -v` | their decoder prints our SRC/DST and all 16-byte payloads, in order |
| B | SP5WWP `m17-coder-sym` (LSF + payloads we choose) → our `m17link decode --format sym` | our LSF CRC passes, callsigns match, payloads match |
| C | SP5WWP `m17-packet-encode -r` (SMS, AB1CD → N0CALL, CAN 3) → our `tools/analyzer/m17analyze.py`, as 48 kHz baseband and as 240 kS/s IQ (+25 kHz, noise; FM by numpy in the harness) | one transmission each, callsigns, CAN, text, packet CRC OK |
| D | our `m17link gen --mode packet` symbols → SP5WWP `m17-packet-decode -c` | their decoder prints our text, LSF CRC and payload CRC match |

Our `sym` format is int8 symbols (±1, ±3); theirs is float32. The harness converts in Python. All signals are
synthetic; nothing touches RF or a radio.

## The other implementation

| Project | License | Commit |
|---|---|---|
| [M17-Project/libm17](https://github.com/M17-Project/libm17) | GPL-2.0 | `c749bb409c624baf3c189156c1c930630e981db1` |
| [M17-Project/M17_Implementations](https://github.com/M17-Project/M17_Implementations) (SP5WWP tools) | GPL-2.0 | `92630c350573ee80d4c47888b0e15b53e9e41110` (with submodules) |

**License boundary:** no GPL code is copied into this repository, linked or imported. The harness only starts their
programs as separate processes and parses their text output. The M17 address encoding in the harness is written from
the specification.

## Running it

Build their tools outside this repository (libm17 as a shared library, then `m17-coder-sym` and `m17-decoder-sym`
against it, e.g. with `-Wl,-rpath,<libm17 dir>`), then:

```bash
python3 tools/crosscheck/crosscheck.py --ours build/tools/cli/m17link --sp5wwp <M17_Implementations>/SP5WWP
```

Exit status 0 means both checks passed. Record the output and both commits in TEST_REPORT.md.

## Trusted-frame errors at low CNR

Investigated in Phase 2 ([VOICE_QUALITY.md](VOICE_QUALITY.md), [THROUGHPUT.md](THROUGHPUT.md)): the data-stream trust
threshold was not applied after a resync because the LSF state was cleared. The call's data type is now kept across
resyncs (from the LSF, or from LICH chunk 2), and data-only streams are trusted only with ≤ 9 corrected bits (voice
≤ 18). Wrong trusted frames over the CNR 5–8 dB sweep went from 270 to 14 (CNR 6: 83 → 0); regression test
`test_data_stream_trust_survives_resyncs`.
