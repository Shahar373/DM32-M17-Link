# After RC1 on the radio: engineering assessment (2026-12-17)

Input: the [operator-reported hardware results](OPERATOR_HARDWARE_RESULTS.md) and the
[experimental gateway](../architecture/EXPERIMENTAL_RF_GATEWAY.md). This is an assessment. It starts no phase. Each item
says which of these it is: **implemented** (code in `develop`), **hardware-confirmed** (operator-reported),
**experimental** (operator's lab, not in the repo) or **planned**.

## A. Firmware stabilization and the notification bug

- **Superseded 2026-12-17** by the corrected operator observation and the implemented fix in
  [HEBREW_NOTIFICATION_BUG.md](HEBREW_NOTIFICATION_BUG.md) (M17Link owns the M17 inbox and notification).
- Original text: KI-14 has a known cause: the banner takes the radio decoder's Latin-1-only text
  ([HEBREW_NOTIFICATION_BUG.md](HEBREW_NOTIFICATION_BUG.md)). The proposed fix sits in the banner path and uses the
  inbox's own UTF-8 to display conversion. It needs no new font. The estimate is +150 to 400 B flash (not measured),
  0 B static RAM and no new UI stack frame. **Planned**, in a post-RC1 image (RC2 or Preview 1.1). RC1 stays frozen.
- The same image should close the read-back gap: the owner compares the installed program flash with `9cccd8fc…`
  (kit stage B / `5_CHECK_READBACK_FILE.bat`). **Pending.**
- The stack margins on the radio (`m17_stack`, HW-F12/F18) have not been read. The UI task is at its floor (640 B), so
  any UI fix must keep its frame shallow.

## B. Persistent bidirectional Telegram ↔ M17 service

- **Implemented:**
  - `sdr/m17link_sdr` (RX: SDR → decoder → Telegram notifier, with a device lock and mock-tested Telegram).
  - `gateway/` (cable/KISS gateway, FastAPI + SQLite, mock Telegram).
- **Experimental:** TX through a Pluto, and Telegram → radio (operator scripts).
- **Missing for a service:**
  - A TX modem path in the repo (M17 packet encoder → IQ → Pluto) with a per-device frequency correction.
  - A half-duplex scheduler: no RX while transmitting.
  - A queue held in SQLite (no automatic resend after a restart, per the project rules).
  - An allow-list and rate limits.
  - A supervisor (systemd or a Windows service).
  - Health endpoints.
  - Logs without tokens.
- Recommendation: build it as a new `sdr/` mode or a sibling package that reuses `gateway/` storage and Telegram code,
  not inside the firmware. **Planned.**

## C. Raspberry Pi 5 with the existing SDRs

- The RSP1B needs the SDRplay API service on ARM64. The SDRplay API supports ARM64 Linux. Whether SDRconnect or the
  repo's chosen source runs headless on the Pi has not been checked. **Not verified.**
- For the Pluto: libiio and SoapyPlutoSDR are available on the Pi. USB 2 bandwidth is enough for narrow M17 rates.
- The SDK and gateway run on aarch64 in CI (`apps-arm64`). Nothing has run on a real Pi (HW-P1…P7).
- Risk: CPU load of two SDR streams plus the decoder on a Pi 5 is unmeasured. Measure it on the Pi first, receive-only.

## D. Acknowledgements, retry and message IDs

- RC1 sends plain M17 packet text. It has no message id on the air and no receipt for packet SMS. Messenger V2 delivery
  states exist only in `m17link-experimental` (SIMULATION).
- Two options:
  1. Gateway-only: the gateway adds an id inside the text (for example a short suffix) and deduplicates on receipt. It
     cannot know that the radio received a message.
  2. A radio-side receipt, the existing VD receipt path. This needs firmware, a decision on the on-air format and
     flash/RAM.
- The Phase 27A rule "do not change the on-air protocol" applies. Option 2 is an owner decision for a later phase.
  Option 1 is safe now. **Planned.**

## E. Layer separation

Use the layers L0–L5 of [EXPERIMENTAL_RF_GATEWAY.md](../architecture/EXPERIMENTAL_RF_GATEWAY.md):
- The firmware (L0) does not change for the gateway.
- The RF front end (L1) is a driver behind a source/sink interface: synthetic, recorded, RSP1B, Pluto.
- The modem (L2) is the native `core/` library for both directions.
- The transport (L3) holds ids, dedup and the queue.
- The bridge (L4) holds policy.
- Telegram (L5) sits behind the existing mock interface.

With this split every layer except L1 can be tested in CI without hardware.

## F. Blockers to daily use

1. KI-14: incoming Hebrew is unreadable in the notification. The user must open the inbox.
2. Nothing makes delivery reliable: no ack, no retry, no dedup. All of these are missing.
3. The gateway is a set of operator scripts on a PC. It is not a supervised service, and the PC must stay on.
4. Pluto frequency correction is by hand and per unit.
5. The licence holder's decision on unattended third-party traffic.
6. The installed RC1 bytes are not confirmed against the release (read-back pending).

## G. Stages made redundant

- **Phase 27B group "install and boot"** (the boot tests of the 56-test plan) is covered by the operator's report. It
  is not covered as the plan's recorded evidence. The plan's other groups (stack readings, location OFF after restart,
  Remote TX off after restart, DMR/FM regressions) are not covered.
- Phase 12.1's RSP1A → Telegram result is superseded for RC1 by the RSP1B result (HW-R6).
- HW-S2 (RSP1B) is answered for the operator's decoder. HW-S5 is answered for the Pluto as a transmitter.
- The cable/KISS gateway design is not redundant. It is the only path where the radio itself transmits a gateway's
  traffic under its own TX rules. The over-the-air gateway is a second, independent option.

## H. Work that can run in parallel without firmware conflicts

| Track | Files | Touches firmware? |
|---|---|---|
| KI-14 fix (banner) | `firmware/rf_tree/core/m17link/*`, new overlay | yes, only this track |
| Simulator: route `m17msg` through the real decoder (repro test for KI-14) | `firmware` host simulator only | simulator only, coordinate with the KI-14 track |
| TX modem + Pluto sink in `sdr/` (synthetic-tested) | `sdr/m17link_sdr/*`, tests | no |
| Gateway transport: ids, dedup, queue, allow-list, rate limit | `gateway/` or new package | no |
| Pi 5 bring-up plan and install script (no RF) | `tools/`, docs | no |
| Hardware results template and issue form for operator reports | `.github/ISSUE_TEMPLATE`, docs | no |

## I. Memory budget of RC1

From [MEMORY_REPORT.md](MEMORY_REPORT.md):

| | Used | Of | % | Free | Above the mandatory reserve | Planning target |
|---|---|---|---|---|---|---|
| Flash | 697,356 | 901,120 | 77.39 | 203,764 | 170,996 (32 KiB reserve) | ≤ 82 % → about 41,600 B more |
| RAM | 175,888 | 211,456 | 83.18 | 35,568 | 27,376 (8 KiB reserve) | ≤ 85 % → about 3,850 B more |
| UI stack | – | – | – | 640 | 0 above the 640 B floor | – |

- The KI-14 fix fits easily: it needs flash only.
- A radio-side receipt or message-id feature would fit in flash. RAM is the limit: about 3.8 KB to the 85 % target.
- The UI stack has no margin. A new UI feature must not deepen the deepest UI call chain.
- A gateway outside the radio costs the firmware nothing.
