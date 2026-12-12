# Installing the M17Link plugin in OnAir

**Status: HOST_VERIFIED, not verified in OnAir.** The plugin passes our stand-in host test
(`tests/unit/test_onair_host.c`), which uses OnAir's ABI header verbatim. It has **not** been loaded in a real OnAir
installation, on any platform. Do not report it as working in OnAir until someone has done the checks below.

## Package

`tools/scripts/package_onair.sh` builds `build/packages/m17link-m17-0.1.0.onairplugin`. The Windows package script
adds `m17link-m17.dll` to it. It is a zip holding `manifest.json`, `m17link-m17.so` (Linux) and/or
`m17link-m17.dll` (Windows), `LICENSE.txt` and `THIRD_PARTY.txt`. The manifest asks for OnAir 4.3.0 or later, plugin
ABI 1, and one permission, `audio-out`, for the Codec 2 voice.

## Install

OnAir's documentation (`docs/plugins.md` in the OnAir repository, read at v4.3.0 and v5.1) gives two ways that need
no signing:
1. install the `.onairplugin` file from OnAir's plugin manager, or
2. unzip it into a folder of its own under OnAir's `plugins/` directory.

On first enable, OnAir asks to allow `audio-out`. OnAir runs plugins in its own process. If one crashes, OnAir starts
in safe mode next time, and the plugin can be removed from there.

## Acceptance checks (to do in a real OnAir 4.3.0 or later)

Use the synthetic recordings in `captures/synthetic/` (SigMF, 240 kS/s variants via `m17link gen --rate 240000`).
No antenna and no transmitter are needed.

| # | check | pass |
|---|---|---|
| 1 | the plugin loads and the mode "M17 (M17Link)" appears | listed, no safe-mode restart |
| 2 | packet recording through OnAir's file source | the text appears with CRC ok |
| 3 | voice recording, with libcodec2 present | about 10 s of continuous speech, no gaps at a clean level |
| 4 | BERT recording | 0 bit errors on the clean file |
| 5 | the same files in OnAir's native M17 mode | same callsigns, CAN and packet text |
| 6 | disable / remove the plugin | OnAir keeps running |

Record the OnAir version, OS, the plugin package SHA-256 and the result of each check in
`docs/development/TEST_REPORT.md`. Only then may the status above change.
