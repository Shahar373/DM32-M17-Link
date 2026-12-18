<!-- SPDX-License-Identifier: MIT -->
# RC2 boot experience: restored Phase 11 logo and startup melody D

Status: **HOST, SIMULATION and BUILD verified. Not verified on hardware.** Profile `m17link-preview-next` only.
RC1 (`1579c0e`, `m17link-preview`) is unchanged: same configuration, same image size (697,404 B at the develop base).

## 1. Boot screen: why RC1 does not show the Phase 11 logo

`core/ui/m17l_splash.c` picks the screen at compile time:

| `CONFIG_M17LINK_SPLASH` | `CONFIG_M17LINK_BOOT` | `CONFIG_M17LINK_SPLASH_MIN` | Screen drawn |
|---|---|---|---|
| 1 | 1 | any | Preview 1 screen (`m17l_boot.c`: "M17LINK / Preview 1 / RadioFoundry <ver>") |
| 1 | 0 | 1 | Phase 11 minimal screen: black, blue radio badge, lowercase "shahar" in light gray, no other text |

`CONFIG_M17LINK_BOOT=1` wins over `SPLASH_MIN`. `m17link-preview` sets it (RC1 behavior, kept). `m17link-preview-next`
now sets `CONFIG_M17LINK_BOOT=0`, which restores the original screen. No second splash exists.

Screenshots (SIMULATION, `uiSimNext --geom 240x320 --script splash`):
[restored](boot-screens/boot_restored_240x320.png), [RC1/previous](boot-screens/boot_rc1_preview_240x320.png).

## 2. Startup melody D (Signature)

Only D is compiled. Table in `core/radio/beep.c` (`p_startup`), tuples `(Hz, ms)` with a silence segment after each tone:

| Tone | Hz | Sound ms | Gap ms |
|---|---|---|---|
| 1 | 587 | 145 | 45 |
| 2 | 880 | 170 | 50 |
| 3 | 1109 | 240 | 95 |
| 4 | 988 | 120 | 40 |
| 5 | 880 | 140 | 45 |
| 6 | 1175 | 560 | 150 |

Total 1800 ms. It uses the existing beep engine: 2 ms fades at every segment edge, no WAV, no audio buffer, no new library,
no blocking delay.

### Behavior (`radio_sm.c`, `startup_tone_poll`)

| Rule | Implementation |
|---|---|
| Once, at normal power-on | State machine 0/1/2, reset in `radio_sm_init` only. Recovery and update mode run other firmware. |
| Nonblocking | Started from the radio poll; the receiver is initialized before and is not delayed. |
| Start window | Waits up to 1.5 s for the volume to be known; gives up after 4 s. |
| Volume, mute, silent | Level is `beep_level_now()` (Settings > Sound beep level and volume), capped at 40. Level 0 plays nothing. |
| Incoming audio first | Skipped or stopped when a signal opens, voice streams or host audio is active. |
| PTT | `ptt_request` calls `beep_stop()`: the tone route is cleared at once and the melody never holds keying (`permit_busy`) or reaches the modulator. |
| RF | The melody never keys the transmitter. |
| Emergency | Any later beep or alert replaces it (a new beep replaces a playing one). |

### Boot Sound ON/OFF

A persisted toggle was **not** added: Phase 27A forbids new persistent storage in Preview. Instead:

* Runtime: Settings > Sound beep level 0 silences the melody (it also silences all beeps).
* Build time: `M17LINK_STARTUP_TONE=n`.

## 3. Exact build flags

| Goal | Command |
|---|---|
| Default RC2-next (logo + melody D) | `sh firmware/scripts/build_profiles.sh m17link-preview-next` |
| Logo only, no melody | `M17LINK_STARTUP_TONE=n sh firmware/scripts/build_profiles.sh m17link-preview-next` |
| Previous Preview 1 screen in RC2-next | `M17LINK_PREVIEW_BOOT=CONFIG_M17LINK_BOOT=1 sh firmware/scripts/build_profiles.sh m17link-preview-next` |
| Change the melody | Edit `p_startup[]` in `core/radio/beep.c` (overlay 1660), keep `BEEP_SEGS_MAX` (13) segments or fewer |

## 4. Resources (BUILD, C-SKY, develop `a40a9af` base)

| Build | Flash B | RAM B |
|---|---|---|
| preview-next, base | 703,808 | 176,032 |
| preview-next, boot branch, melody ON | 704,524 (+716) | 176,032 (+0) |
| preview-next, boot branch, melody OFF | 704,152 (+344) | 176,032 (+0) |
| preview (RC1), boot branch | 697,404 (+0) | 175,888 (+0) |

The melody costs +372 B flash and 0 B RAM. The rest of the flash delta (+344 B) is the splash change. Free stack is identical in
every task (ui 640, input 396, dmrrf 436, host 1228, radio 716, audio 1620, dmr 708, gps 988, start 676, irq 1496);
`stack_gate` passes. Preflight: only Lean's network features are missing, as for every Preview image.
Melody-on image SHA-256: `16b100cede2dcf2a80d35af2bbf632a9effd9a7991659aa20f6b1404e0e9ee7e`.
Startup and audio-init timing: **not measurable without hardware** (one `beep_play` call per power-on).

## 5. Tests

| Test | Result | Label |
|---|---|---|
| `beepStartupTest` (exact tuples, 1800 ms, cap, gentle first block, stop, level 0) | 25/25 | HOST |
| `radioStartupToneTest` (once, silent at level 0, PTT stops it, DMR key-up still transmits, RX stops it, later beep replaces it) | 17/17 | SIMULATION |
| Flag off: `radioFeaturesTest` 1617, `radioCoreTest` 7305, `sigToneTest` 411, `m17VoiceBeepTest` 26 | pass | HOST |
| `run-m17l-next` sim flows (including the Hebrew banner flows of KI-14) | pass | SIMULATION |
| `tests/preview` | 71 passed, 69 skipped | HOST |

## 6. Physical validation checklist (owner, NOT VERIFIED)

1. Power on at normal volume: logo shown, melody plays once, no click or pop at start or end.
2. Volume knob at minimum and maximum: melody is gentle and not distorted.
3. Beep level 0 (Settings > Sound): silent power-on.
4. Press PTT during the melody: it stops at once, transmit starts normally, no melody in the transmitted audio.
5. Receive a signal during the melody: it stops, received audio is clean.
6. Power on with a signal present: the melody is cut when it opens.
7. Time from power-on to receiver ready: unchanged against RC1.
8. Firmware recovery and update mode: no melody.
9. Power cycle repeatedly: no amplifier artifacts, melody once per boot.
