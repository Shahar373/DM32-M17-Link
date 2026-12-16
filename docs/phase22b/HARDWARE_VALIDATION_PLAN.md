<!-- SPDX-License-Identifier: MIT -->
# Phase 22B hardware validation plan

Nothing in Phase 22B ran on a radio. These checks need the owner (or a supervised session) and a DM-32UV with a
build that contains IR-22B-1. They do **not** transmit: run them with the antenna connected to a dummy load or with
the radio's TX inhibited anyway, as a precaution, and confirm the TX indicator never lights.

| ID | Check | Pass criterion | Needs |
|---|---|---|---|
| H-22B-1 | **No transmission** from the Audio Test menu: enter every item, record, play, cancel, press PTT while recording and while playing | TX LED never lights; a monitoring receiver / SDR on the channel hears nothing; PTT leaves the menu without keying until released and pressed again | IR-22B-1 (e) |
| H-22B-2 | Menu absent in daily, lean and integration builds | build without `CONFIG_M17LINK_AUDIO_DIAG`: linker map has no `m17l_adiag_` symbol | build only (no radio) |
| H-22B-3 | Stack and RAM: `m17_stack` watermark of audio and UI tasks after 10 takes of each kind | audio task free ≥ 1,400 B (expected ≈ 1,560), UI task free ≥ 300 B; free heap unchanged after exit | radio |
| H-22B-4 | Timing: per-block time of `m17l_adiag_mic_block` (1600 and 3200) and `play_block` on the CK803S | below the 20 ms block period with margin (same as the TX/RX path); no audio underruns heard | radio + cycle counter |
| H-22B-5 | Listening: record normal and shouted speech (Hebrew), 3200 and 1600, existing chain vs ceiling 16000 | shouted takes: no audible crackle with 16000; normal takes: no difference; the owner prefers 16000 or hears no loss | IR-22B-2 build |
| H-22B-6 | Screens on the display: every screen of the gallery in English and Hebrew | text inside the 240 px width, readable, RTL correct, warnings visible | radio |
| H-22B-7 | Errors: start "Original" with the 6,144-B pool; record < 0.3 s; lend no codec memory (test build) | "Memory unavailable", "Empty recording", "Codec unavailable", and the menu stays usable | radio |
| H-22B-8 | Repeated entry/exit (50 times) and cancel in every state | no lock-up, no leftover audio after exit, the normal receive playback works after leaving the menu | radio |
| H-22B-9 | 1600 start-up click | audible on the current build; gone after IR-22B-3 | radio |
| H-22B-10 | Raw-mic headroom: raw peak readings at gain steps 0, 5, 10 when shouting | raw clipping count stays 0 (the ADC is not the limit); confirms `MIC_PCM_DB` 24 (provisional upstream) | radio |

Record results as HARDWARE with the build identity, in a new `docs/phase22b/HARDWARE_RESULTS.md`.
