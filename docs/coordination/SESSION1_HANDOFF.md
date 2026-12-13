# Session 1 handoff

For whoever continues the host side: a Session 1 cycle, Codex/ChatGPT or Shahar.

## Where things are

| Area | Entry point | Notes |
|---|---|---|
| KISS client, reconnect | `host/sdk/python/m17link/client.py` | a write during the reader's reconnect raises "link down: reconnecting". The writer retries one immediate reopen |
| Status parsing (v1, ext v1, v2) | `kiss.parse_status`, `kiss.seq_advanced`, `kiss.pack_status_ext` | `HOST_FIRMWARE_API_PROPOSAL.md` §1–2 |
| Stream bearer, completion, abort | `bearer.M17StreamBearer` | `_wait_radio_idle`, `_await_completion`, `_v2_result`, `_abort` |
| Pacing (CR-001) | `pacing.py` | absolute deadlines, lead 3 frames |
| DATA ONLY | `data_only.py`, `data_session.py` | radio CAN adoption, exact-duplicate drop |
| APL file transfer | `apl.py`, `file_session.py` | Studio: Messenger → Files |
| Adaptive transport | `transport_model.py`, `tools/benchmark/adaptive_transport.py` | experimental, the operator chooses |
| Quick replies (Q-3) | `quick_replies.py`, `studio/m17link_studio/quick_replies_view.py` | edit and save only, no transport yet |
| Simulator | `peer_sim.py` | firmware-aligned with `ext_status=True` |
| Hebrew reference | `bidi.py` | Session 3's file, kept byte-identical |
| Studio | `studio/m17link_studio/app.py` | Messenger tab holds Conversations, Protocol tools, DATA ONLY, Files, Quick replies |

## Firmware conformance vectors

```bash
python tools/crosscheck/firmware_status_vectors.py --ref origin/claude/gracious-curie-y7kgt7
```

The script needs a C compiler (`cc`). It reads Session 2's `m17_tnc.c` with `git show`, compiles it with a fake radio
in a temporary folder and writes `tests/fixtures/firmware_status_v2.json`. Commit the fixture when the firmware
changes, then run `pytest tests/sdk/test_firmware_status_conformance.py`.

## Tests

```bash
python -m pytest -q tests
```

Studio tests need PySide6 and run headless with `QT_QPA_PLATFORM=offscreen`. The voice pipeline tests need the CLI
build (`cmake --build build`) and Codec2 (`tools/scripts/build_codec2.sh`). Otherwise they are skipped, not failed.

```bash
python tools/benchmark/fault_campaign.py --n 1000 --seed 20261213 --out docs/development/FAULT_CAMPAIGN.md
```

This regenerates the report. It exits 1 on any undetected corruption or other violation.

## Rules that hold for every change here

- The host never arms TX itself; only the operator's answer on the radio does. Nothing is sent automatically.
  Auto-ACK is off on a physical radio (Q-4).
- A field the radio does not report is shown as "not reported", never as 0 or "off".
- Simulated results are labelled SIMULATION and never presented as hardware results.
- Do not edit `bidi.py`, `test_bidi.py`, `HEBREW_SUPPORT.md` or `RADIO_UI_REDESIGN.md` alone: Session 3 owns them, and
  the copies here are identical on purpose.

## Last full test run

See the Draft PR description; it carries the counts of the last run on the branch head.
