<!-- SPDX-License-Identifier: MIT -->
# Phase 22C: on-device Audio Test and codec evaluation

Start with [EXECUTIVE_SUMMARY.md](EXECUTIVE_SUMMARY.md), or [REPORT_HE.md](REPORT_HE.md) in Hebrew.

| Topic | Documents |
|---|---|
| Design | [AUDIO_ARCHITECTURE.md](AUDIO_ARCHITECTURE.md), [AUDIO_SELFTEST.md](AUDIO_SELFTEST.md), [AUDIO_STATE_MACHINE.md](AUDIO_STATE_MACHINE.md), [BUFFER_OWNERSHIP.md](BUFFER_OWNERSHIP.md), [RECORDING_FORMATS.md](RECORDING_FORMATS.md) |
| Codecs | [CODEC3200.md](CODEC3200.md), [CODEC1600.md](CODEC1600.md), [STARTUP_CLICK.md](STARTUP_CLICK.md), [LIMITER_STUDY.md](LIMITER_STUDY.md) |
| Measurements | [MEMORY_REPORT.md](MEMORY_REPORT.md), [PERFORMANCE.md](PERFORMANCE.md), [TEST_RESULTS.md](TEST_RESULTS.md), [AUDIO_DASHBOARD.html](AUDIO_DASHBOARD.html) |
| Status | [KNOWN_ISSUES.md](KNOWN_ISSUES.md), [LICENSING_STATUS.md](LICENSING_STATUS.md), [MASTER_CHECKLIST.md](MASTER_CHECKLIST.md), [HANDOFF.md](HANDOFF.md) |
| Next | [HARDWARE_VALIDATION_PLAN.md](HARDWARE_VALIDATION_PLAN.md), [INTEGRATION_REQUESTS.md](INTEGRATION_REQUESTS.md) |
| Users and testers (Hebrew) | [USER_GUIDE_HE.md](USER_GUIDE_HE.md), [RECORDING_SCRIPT_HE.md](RECORDING_SCRIPT_HE.md), [RESULTS_FORM.html](RESULTS_FORM.html) |
| Screens and audio | [gallery](../development/ui-previews/phase22c/GALLERY.html), [PDF](../development/ui-previews/phase22c/GALLERY.pdf), [audio comparison](../development/ui-previews/phase22c/AUDIO_COMPARISON.html) |

## Reproduce

```sh
firmware/scripts/build_profiles.sh --prepare                       # the tree with overlays 0001..1300
make -C firmware/_work/pr/tests/host run-m17l-atest m17VoiceAtestTest && firmware/_work/pr/tests/host/m17VoiceAtestTest
tests/audio-selftest/run_all.sh                                    # glue: levels, fuzz, ASan, UBSan, Valgrind
python -m pytest -q tests/audio-lab/test_phase22c_atest.py
python tools/ui_previews/phase22c_gallery.py                       # the gallery (uiSim)
python tools/audio-lab/scripts/make_phase22c_audio.py              # synthetic audio + comparison page
python -m audiolab atest my_recording.wav                          # from tools/audio-lab: offline reproduction
```
