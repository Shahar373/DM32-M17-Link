# Phase 27A synthetic diagnostics examples (SYNTHETIC)

Invented snapshots of an `m17link-preview` radio read by the real collector code. **None is a radio reading.** Regenerate with `python tools/phase27a/make_diag_examples.py`.

| Example | What it shows | Overall | Answers | Summary | Report |
|---|---|---|---|---|---|
| `healthy` | nothing wrong after 10 minutes | **PASS** | [answers](healthy/answers.txt) | [summary](healthy/summary.txt) | [report](healthy/report.html) |
| `low_stack` | the radio task's stack nearly used up | **WARN** | [answers](low_stack/answers.txt) | [summary](low_stack/summary.txt) | [report](low_stack/report.html) |
| `low_heap` | the heap nearly used up | **WARN** | [answers](low_heap/answers.txt) | [summary](low_heap/summary.txt) | [report](low_heap/report.html) |
| `audio_exhaustion` | the Audio Test ran out of its 8192-byte memory | **WARN** | [answers](audio_exhaustion/answers.txt) | [summary](audio_exhaustion/summary.txt) | [report](audio_exhaustion/report.html) |
| `unexpected_restart` | a watchdog restart with a crash record | **WARN** | [answers](unexpected_restart/answers.txt) | [summary](unexpected_restart/summary.txt) | [report](unexpected_restart/report.html) |
| `missing_fields` | a partial answer: one view missing, keys missing | **WARN** | [answers](missing_fields/answers.txt) | [summary](missing_fields/summary.txt) | [report](missing_fields/report.html) |
