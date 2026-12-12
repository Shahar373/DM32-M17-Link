# Windows validation (no radio, no RF)

Eight steps on a Windows x64 PC with the M17Link Windows package. Everything here uses the **SYNTHETIC** recordings
that come with the package: no radio, no SDR, nothing is transmitted. The same checks run on GitHub's Windows runner
for every push (CI job `windows-validation`, report `selftest_report.json`).

## Before you start

1. Unzip `M17Link-0.1.0-windows-x64.zip` (from the Alpha 0.2 release, folder `windows\`) to `C:\m17link\win`.
   Below, `C:\m17link\win\M17Link-0.1.0-windows-x64` is called `<pkg>`.
2. Python 3.9 or newer from python.org ("Add to PATH" ticked), then:

```bash
py -3 -m pip install numpy PySide6 pyserial
```

3. Open a Command Prompt in `<pkg>`.

`libcodec2.dll` (Codec 2, LGPL-2.1) ships in `bin\`, `sdk\python\m17link\` and `sdk\c\lib\`, with its licence and
complete source in `third_party\codec2\`. Nothing else needs installing for voice.

## The eight steps

| # | Step | Command or action | Expected result |
|---|---|---|---|
| 1 | Launch Studio | `run_studio.bat --demo` | The Studio window opens with a yellow **SYNTHETIC** banner. Tabs: Dashboard, Timeline, Packets, Frame inspector, Signal, SDR research, Communication, Networking, CPS |
| 2 | Load a synthetic capture | Close Studio, then `run_studio.bat --open recordings\m17_voice_data_1600_48k.sigmf-meta` (or: SDR research tab > Browse… > that file > Analyze) | SDR research tab shows one transmission: `N0CALL -> @ALL`, mode `voice+data 1600`, frames 150, LICH failures 0, EOS. The first row is selected |
| 3 | Decode and listen to Codec 2 voice | Open `recordings\m17_voice_3200_48k.sigmf-meta`, Analyze, **Play voice** | About 6 s of a voiced test sound (a vowel with a moving pitch, not speech) from the PC speaker. If the label says "Codec 2 unavailable", it names the reason and the file it looked for |
| 4 | Inspect packet payloads | Open `recordings\m17_packet_sms_48k.sigmf-meta`, Analyze; select the row; **Export payloads…** to a folder | One packet transmission, `packets 1 (crc fail 0)`, text "M17Link synthetic test packet. Not a real station." The payload folder holds `tx001_N0CALL_ALL_packet0.bin` |
| 5 | Inspect simultaneous voice and data | Open `recordings\m17_voice_data_1600_48k.sigmf-meta`, Analyze, Export payloads… | Mode `voice+data 1600`. The folder holds `tx001_N0CALL_ALL.wav` (voice, plays), `tx001_N0CALL_ALL_codec2_1600.c2` (the raw Codec 2 frames) and `tx001_N0CALL_ALL_data.bin` (the data half of each frame) |
| 6 | Export JSONL and CSV | In Studio: **Export JSONL…**, **Export CSV…**. Or on the command line: `m17analyze.bat recordings\m17_packet_sms_240k.sigmf-meta --jsonl events.jsonl --csv tx.csv` | `events.jsonl`: one JSON object per line (`sync`, `lsf`, `stream`/`packet` events, every one with `"source": "SYNTHETIC"`). `tx.csv`: one row per transmission with callsigns, mode, frame counts, CRC results |
| 7 | Verify the OnAir plugin installation | Install `onair\m17link-m17-0.1.0.onairplugin` from OnAir's plugin manager (or unzip it into `%LOCALAPPDATA%\OnAir\plugins\m17link-m17\`), then `py -3 tools\onair\check_onairplugin.py onair\m17link-m17-0.1.0.onairplugin --find-installed` | Package: `PASS` for every rule of OnAir 4.3.0's installer (manifest fields, ABI 1, file names, the Windows DLL exports only `onair_plugin_entry`, `libcodec2.dll` comes with `CODEC2_COPYING.txt`). Installed copy: every file identical. In OnAir the mode list shows "M17 (M17Link)" |
| 8 | Run the host self-tests | `selftest.bat` (after step 7: `selftest.bat --onair-installed`) | 18 lines `PASS`, `RESULT: PASS`, exit code 0; `selftest_report.json` written next to it |

### What `selftest.bat` checks (step 8)

| Check | PASS means |
|---|---|
| CLI and Codec 2 | `bin\m17link.exe info` runs; Codec 2 loads from `bin\libcodec2.dll` |
| Voice 3200 round trip | a synthesized WAV → M17 → decoded WAV longer than 1.5 s with sound in it |
| Packet text | a packet with text → analyzer → the same text |
| Voice + data 1600 | voice plays and the data bytes come back |
| JSONL and CSV | both files written and readable |
| Each synthetic recording (9) | packets, voice 3200 at 48 and 240 kS/s, voice at 8 dB CNR, voice+data 1600, data stream, BERT at 48 and 240 kS/s (BERT: 0 errors over at least 99 frames) |
| OnAir package | the step 7 rules |
| KISS simulator | `m17kiss --sim selftest` against the simulated TNC |
| Studio | the offscreen Studio self-test (analyze, voice, exports); SKIP only if PySide6 is missing |

## Can OnAir 4.3.0 replay a recorded IQ file into the plugin?

Read from OnAir's source at v4.3.0 (`3d3f1ca9`), not tested in OnAir:

- OnAir's file source plays SigMF (cf32, ci16, cu16, ci8, cu8), WAV and BLUE recordings.
- The engine hands IQ to the active plugin mode from `Engine::feedReceiver` (`core/src/engine/engine.cpp`) whatever
  the source is; `app/plugin/plugin_app.cpp` passes the source's sample rate in the plugin's IQ metadata.
- So a recording played through OnAir's file source **should** reach the M17Link plugin. Use the 240 kS/s recordings
  (`m17_packet_sms_240k`, `m17_voice_3200_240k`, `m17_bert_240k`): the plugin's manifest asks for 240,000 S/s.

**Status: not verified.** Whether it works is recorded at hardware gate HW8 (OPERATOR_VALIDATION.md), the first time
OnAir is run with the plugin. Until then the plugin is "checked against OnAir's install rules", not "works in OnAir".

## If something fails

| Message | Meaning |
|---|---|
| `libcodec2.dll not found: it ships next to m17link.dll in the Windows package; or set M17LINK_CODEC2 to its full path` | the package folder was moved apart; unzip it again whole |
| `nothing decoded: check the sample rate and the channel offset` | the file is not one of the synthetic recordings, or its `.sigmf-meta` sample rate is wrong |
| `No module named PySide6` | step 2 of "Before you start" |
| self-test `FAIL` line | it states what was expected and what was found; send `selftest_report.json` |
