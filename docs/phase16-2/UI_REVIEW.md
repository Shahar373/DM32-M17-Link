# Phase 16.2J: UI review

Gallery: [../development/ui-previews/phase16-2/index.html](../development/ui-previews/phase16-2/index.html), 23
real screenshots (offline page, no external resources). **Label: SIMULATION.** Studio was rendered with Qt offscreen on
Linux; web pages were rendered with headless Chromium (Playwright) against the local demo services. They show real
rendering of the real code, but not a Windows desktop and not a phone (the mobile shots are a 390 px viewport).

Regenerate: `python tools/phase16_2/gallery.py` (writes the PNGs and `index.html` there; starts the three demo
services on loopback ports, seeds the archive case, then runs `gallery_shots.cjs` and `studio_shots.py`).

## Screens

| # | Screen | What it shows |
|---|---|---|
| 01–02 | Studio start page, stopped / simulation (en) | service cards, mode, SIMULATION banner, health state |
| 03 | Studio diagnostics | "Check components" output |
| 04 | Studio start page (he) | right-to-left layout, Hebrew details |
| 05 | Studio light theme | |
| 06–09 | Home Station overview, messages, conversations, stations | |
| 10–11 | Home Station receiver failure / recovered | fault injected in the demo, state shown and cleared |
| 12–13 | Home Station Hebrew | |
| 14–19 | Station Map: live, station detail, settings with the archive list, restored station, replay, Hebrew | |
| 20–21 | Gateway conversations, queue | |
| 22–23 | Mobile width: Home (he), Map | |

## Findings

| # | Finding | State |
|---|---|---|
| U1 | Studio start page in Hebrew showed English status details ("answering health checks") and a bidi-reordered "Stop what Studio started" button | **fixed** (`DETAIL_HE`, `detail_text()`, new button text); `test_hebrew_status_details_and_simulation_tag` |
| U2 | The SIMULATION tag on a service card was English in Hebrew mode | **fixed** ("סימולציה") |
| U3 | Studio's global toolbar ("Offline demo (SYNTHETIC)", "Open recording", "Stop", "Dark / light") and the status bar ("0 samples processed") stay English in Hebrew mode | open, low: those strings belong to the older Studio main window, outside this session's hub; listed for the next UI pass |
| U4 | "Check components" output is English in both languages (screen 04) | open, low: the text is also pasted into support reports, where English helps |
| U5 | The Studio start page leaves a large empty area under the diagnostics box at 1440×900 | open, cosmetic |
| U6 | Home Station (he): the simulation banner word "SIMULATED", uptime "0h 02m" and the device name stay Latin | by design for the label (the honesty label is the same word in all languages); uptime format open, cosmetic |
| U7 | Station Map: archived stations were reachable only through the API | **fixed**: "Archived stations" list in settings with Restore (screens 16–17), en/he |
| U8 | Contrast: the dark themes were checked visually only; no automated contrast check | open |

No screen shows a real call sign, real location or real credential: all data is synthetic (`SIM…` stations,
mock Telegram, demo tokens created per run and not stored in the gallery).
