# OnAir integration (M17Link Analyzer plugin)

**Status:** HOST_VERIFIED against a stand-in host (`tests/unit/test_onair_host.c`). **Not yet loaded in a real OnAir
installation.**

## What was checked
- **Version.** OnAir (adswill/OnAir, also called OnAir SDR) was cloned at HEAD 7512830, tag v5.1 (a204b150) and tag
  v4.3.0 (3d3f1ca9).
- **ABI header.** `sdk/include/onair_plugin.h` is **byte-identical** in all three, sha256 `88ca9264…c0d`. Plugin
  ABI version is 1.
  - `core/src/plugin/inproc.cpp` and the native M17 decoder are unchanged from v4.3.0 to HEAD.
  - The loader and manifest parser differ only in message strings and an Emscripten branch.
  - So an ABI-1 plugin should load on 4.3.0 through 5.1. That is the reason for `"minimum_onair": "4.3.0"`.
- **License.** OnAir is GPL-3.0-or-later, with 7(b) attribution terms. The SDK header is **CC0-1.0**, and OnAir's own
  docs state that a plugin using only that header is a separate work. Our plugin includes only that header (vendored
  verbatim in `plugins/onair/sdk/`) and links M17Link Core (MIT) statically. The plugin is therefore MIT.
- **Native M17 in OnAir.** OnAir already decodes:
  - LSF, late entry, Codec 2 3200 and 1600 voice through libcodec2
  - SMS packets, BERT frame detection, META text, GNSS and extended callsigns
  - telemetry: CFO, SNR, deviation and inversion

  It has **no** BERT bit-error meter and no measured-vs-estimated split. It is GPL code: we did not read it for
  implementation and copied nothing.

## What the plugin adds (justification)
The plugin is a thin adapter: about 300 lines of C (`plugins/onair/src/m17link_onair.c`), with no decoder code of
its own. It adds:
- **An independent decoder** inside OnAir, so the same IQ can be compared with OnAir's native M17 mode.
- **BERT with measured bit errors** (PRBS9), shown as the `bert` status line.
- **Decoder counters:** LSF CRC failures, LICH failures, untrusted stream frames, coasted frames, FEC-corrected bits.
- **A trusted/untrusted marking** on stream frames.
- **Events** `plugin.m17.lsf` and `plugin.m17.packet` for OnAir automations.

The full research UI (eye diagram, symbol histogram, frame inspector, timeline) stays in **M17Link Studio**, because
the plugin ABI has no custom widgets.

## Wiring (only functions that exist in `OnAirHostApi`)
| Plugin callback | Adapter |
|---|---|
| `onair_plugin_entry(host_abi)` | Returns the vtable when `host_abi >= 1`. Caps: `IQ_SINK \| TICK \| SETTINGS`. **The only exported symbol**, checked with `nm`: core symbols are hidden with `--exclude-libs,ALL` |
| `create` | `m17_iq_rx_new`; `table_define("frames", 5 cols)`; `status("sync","searching")`; `request_iq(0, 240000)` |
| `configure` / `process_iq` | Re-creates the front end at the delivered rate and tune offset, then feeds IQ. Treats `OnAirIqMeta.sample_rate` as the truth |
| core events | `table_row`, `status("station")`, `result_log` for SMS, `emit_event("m17.lsf"/"m17.packet")`, `audio_out(pcm, 160, 8000)` when Codec 2 is available |
| `tick` | `status("counters")`, `status("bert")` |
| `setting_changed` | `tune_offset_hz`, `invert`, `audio` |

**Permissions:** only `audio-out`. No filesystem, network, record or spawn-process.

## Not possible through the ABI (so not designed in)
- TX or PTT
- custom widgets
- audio input
- serial or KISS access
- Android or browser builds
- access to OnAir's own decoder or Codec 2 loader

## Packaging
`tools/scripts/package_onair.sh` produces `build/packages/m17link-m17-0.1.0.onairplugin`, a zip with `manifest.json`,
the library, `LICENSE.txt` and `THIRD_PARTY.txt`; the zip is reproducible (fixed time stamps). `tools/scripts/package_windows.sh`
adds the Windows DLL to the same package, so one file carries Linux and Windows (the CI artifact `windows-x64`). Install
steps and the acceptance checks for a real OnAir: [docs/install/ONAIR.md](../install/ONAIR.md); synthetic 240 kS/s SigMF
inputs: `captures/synthetic/` (`tools/recordings/make_recordings.py`).

| Platform | Library | Status |
|---|---|---|
| Linux | `.so` | Built and tested with the stand-in host |
| Windows | `m17link-m17.dll` | BUILD_VERIFIED with MinGW cross-compilation. CI also builds it with MSVC. **Not loaded in OnAir on Windows yet.** The spec asks to package a Windows DLL only once ABI compatibility is verified: the header and loader checks are verified; a real load is the remaining step |
| macOS | – | not built |

## Next
1. Load the package in OnAir 4.3.0 and 5.1 (Linux and Windows), using a synthetic SigMF file through OnAir's file
   source.
2. Compare our decoder's output with OnAir's native M17 mode on the same file.
3. Submit to the community marketplace only after that. The id `m17link-m17` does not start with "onair", as the
   rules require.
