# Offline replay corpus (SYNTHETIC)

Small, reproducible test material for the next physical validation phase: the same decoder, run offline, on known input. **Nothing
here was recorded from a radio; there are no private recordings.** Voice payloads are a fixed byte pattern, not speech; positions are
synthetic (31.5, 34.5). The M17 encoder is the repository's own (cross-checked against the public M17 golden vectors in `tests/`).

| Case | What it is | Expected decoded events |
|---|---|---|
| `text_clean`, `text_impaired`, `text_hebrew_clean` | VD text with ACK request, 30 dB / 14 dB + 2.5 kHz offset / UTF-8 | one `packet` with the text, `vd_id`, `vd_crc`, `ackreq` true |
| `text_retry_pair` | the same text twice, 0.4 s apart | two `packet`s, the second `vd_repeat` true (`vd_repeats="report"`; default mode would give one) |
| `ack_ok`, `ack_duplicate`, `ack_rejected`, `ack_impaired` | VD ACK results 0 / 1 / 2 and an impaired one | one `ack` with `acked_id`, `result`, `wire_id` |
| `position_v1_clean`, `position_v1_impaired` | VD location v1 | one `location`, `fix_time` null and `position_source` null (v1 has neither) |
| `sms_broadcast` | plain SMS to `@ALL` | one `packet`, no `vd_id` |
| `voice_clean_2s`, `voice_1600_clean` | 50 stream frames (2.0 s) | one `voice`: span 50, 0 missing, EOS seen, `tail_unknown` false |
| `voice_dropout_120ms` | 75 frames, 120 ms dropout at 1.0 s | span 75, 71 ok, 4 missing (measured), EOS seen |
| `voice_no_eos` | last 0.5 s cut | 38 frames, `tail_unknown` true (the loss is *not counted*) |
| `voice_late_entry` | first 0.3 s cut | `frames_lead_missing` 12 (inferred from "a call starts at 0") |
| `silence`, `non_m17_carrier` | digital silence; unmodulated carrier | no message; activity `IDLE`; `OTHER_ACTIVITY` for the carrier |

`expected.json` holds, per case, the generation parameters, the truth that was sent, the IQ duration and the observed events with
their metadata (`snr_db` is an estimate; it is compared with a tolerance of 2.5 dB, everything else exactly).

```bash
PYTHONPATH=sdr:host/sdk/python python sdr/corpus/make_corpus.py --check          # decode and compare
PYTHONPATH=sdr:host/sdk/python python sdr/corpus/make_corpus.py --write-iq DIR   # 18 x <id>.cs16 (26 MB) + manifest.json with SHA-256
```

`--write-iq` produces interleaved little-endian int16 IQ at 250 kS/s, carrier at +50 kHz, for replay through any file source.
The files are not committed (size); the generator is deterministic for a given numpy/C-core build and the per-file SHA-256 is
informational only (floating point may differ between platforms); the decoded events are what is compared.
Labels: SYNTHETIC. Not a measurement of any radio or of the Pluto.

## System-QA command: SDR path vs DM32 host path (Round 8)

```bash
M17LINK_VGW_DIR=<gateway/ of a feature/gateway checkout, 03efe8f or newer> \
  PYTHONPATH=sdr:host/sdk/python python sdr/corpus/compare_backends.py [--json out.json] [--cases text_clean,ack_ok]
```

For each case the SDR decodes the synthetic IQ; the same wire facts then go through the real Gateway DM32 backend (`_on_vd_in`/`_on_vd_ack`,
observer dictionaries as the Gateway's `hostmsg` builds them); both Gateway frames are compared. Exit 0 = no unexpected difference (19 frames:
text clean/impaired/Hebrew/retry, ACK 0/1/2, position v1), 1 = a difference outside the explained list, 2 = no Gateway tree (never a skip).
Voice cases are reported as `DM32_UNSUPPORTED`, SMS as `OTHER_PATH`, silence and the carrier as `NO_FRAME_BOTH`. Label: SIMULATION; the DM32
side is the Gateway's host path fed by dictionaries, not a radio. The explained differences are listed in the script and in
`../docs/BACKEND_INTEROPERABILITY_MATRIX.md` (round 8).
