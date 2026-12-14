# Hebrew localization (Phase 11.2 and 11.3)

Status: **SIMULATION_VERIFIED** for drawing (uiSim of the real radio UI code) and **HOST_VERIFIED** for bidi and input. Readability on the DM-32UV's panel is **BLOCKED_BY_HARDWARE**.

## Coverage

Measured with the keys each source compiles into the image: make's `*.tr` scan files, the same lists `tools/i18n.py --gen --used` builds the tables from. The measure script is in "Reproducing" below.

| Measure | Before Phase 11 (ee04edf) | Now |
|---|---|---|
| Keys used by m17link-integration | 1358 | 1378 |
| Untranslatable (`TRX`: APRS paths, labels such as "RX", "TX", "ID") | 53 | 53 |
| Applicable keys (in he.po and used) | 1305 | 1325 |
| Translated | 285 (21.8%) | **1325 (100%)** |
| m17link-experimental (Home E) | — | 1325 of 1325 (100%) |
| he.po as a whole (every build's keys) | 308 of 1534 (20%) | 1361 of 1567 (87%) |

The brief asked for at least 90% of applicable strings and 100% of reachable screens. Every string the integration and experimental builds compile has a Hebrew entry. Every screen the menu audit reaches (`m17lMenuAudit 6`, home D: 79 screens, 46 distinct) takes its fixed text from keys that all have Hebrew; callsigns, numbers and message text stay as they are, and the glossary's Latin terms stay Latin.

The 206 keys of he.po that remain untranslated are keys that neither Hebrew profile compiles, mostly from features those profiles leave out: zone share (37), DMR trunking (28), SFR (22), satellite (16), APRS (10), hotspot (10), USB network (7). They would show in English if a later profile turned those features on. KNOWN_ISSUES lists them.

## How it is built

- `tools/radio_ui/he_phase11.json` holds the Phase 11 translations, key to Hebrew (1053 entries).
- `tools/radio_ui/he_translations.py core/ui/lang/he.po` merges the older Session 3 table and the Phase 11 table into he.po.
- Overlay `0304-m17link-hebrew-coverage.patch` carries the resulting he.po. Overlays 0305 and 0306 add the keys of the messaging changes and the voice message screen; 0307 shortens two rows.
- `CONFIG_LANG_HE=y` is in m17link-integration and m17link-experimental. English stays the default language at power-on, and Hebrew is chosen on the radio (Settings, Language).

Flash cost: +25,632 B in integration for the full table. RAM is unchanged, because the tables are `const`.

## Rules followed

- One key, one English source, one Hebrew string (RadioFoundry AGENTS.md). No test compares displayed text: tests use screen names, rows and `expect:shows` on values.
- Latin is kept for protocol and unit names: see HEBREW_GLOSSARY.md.
- Imperatives are plural and gender-neutral ("בחרו", "נסו"). A confirmation prompt reads "יש לבחור שוב X כדי ...".
- No Hebrew text is cut on the screens checked. `uiSim --ellipsis` (gallery screens and settings pages) found four quick-menu labels and the Band scope row cut; they were shortened (0304). The Phase 11 visual package then showed two rows of Messages > Sharing and receipts cut, a screen `--ellipsis` does not visit: "New messages go" and "Final letters by themselves". Overlay 0307 shortens them to "שליחה" and "סופיות אוטומטית", and `tests/tools/test_he_row_fit.py` checks every row of that screen. The M17 Apps screens are not in the `--ellipsis` sweep; the visual package is the check for them (KNOWN_ISSUES).
- No string tells the operator something the radio has not measured. "delivery unknown" became "מסירה לא ידועה", never a softer word that suggests it arrived.

## RTL and bidi (11.3)

- The radio's C bidi port (`firmware/rf_tree/core/ui/m17h_text.c`) draws the 20 sentences from the brief: Hebrew with callsigns, dBm, MHz, percentages, times, parentheses and hyphen prefixes. `tests/sdk/test_m17h_diff.py` checks the drawn order against the project's reference and against the full UAX #9 of python-bidi, and checks the round trip back to logical order.
- Home E draws a signal value apart from its label (`value_line` in `m17l_home.c`), so "-85 dBm" keeps its minus sign in front of the digits inside a right-to-left line. Home D does not, and shows "dBm 95-" in Hebrew (KNOWN_ISSUES).

## Input (11.3)

The editor (`m17h_input.c`, the Write screen in `m17link_ui.c`):

| Requirement | Where |
|---|---|
| Language indicator | the title bar's right side: "עב", "ABC", "abc", "123" (`m17h_in_lang_name`); `#` changes it |
| Current letter while multi-tapping | the open key's characters are listed with the current one marked, until the tap time passes |
| Bytes used and left | "n B  m left  k lines"; a Hebrew letter takes two bytes; warning color under 2 bytes left |
| Cursor | a 2 px bar that moves with the bidi order of the line (`in_line`) |
| Word delete | hold `*` deletes the word before the cursor (it used to clear the whole text) |
| Draft kept | `CONFIG_M17LINK_MSG_UX`: one RAM draft follows the typing; leaving with a held Back (the global Home shortcut, not changed) keeps it; Write to the same destination restores it |
| Discard asks first | Discard needs two Selects; each visit asks again |
| Layouts A and B | A (alphabet order) at power-on; B (phone) on the Messages settings screen |
| Final letters | automatic at a word's end, or by themselves (setting) |

Tests:
- `tests/unit/test_m17h_input.c` (ctest `m17h_input_unit`): the brief's sentences typed key by key in both layouts, word delete, final letters.
- `m17lInputTest` (`make -C firmware/_work/pr/tests/host run-m17l-input`): the editor on the real UI code, with draft restore, discard once and twice, held-Back keep, and word delete. Home D: 172 checks; Home E: 174; without MSG_UX: 129; layout B: 172; all passed.
- docs/development/KEYPAD_INPUT_TESTS.md lists the sentences.

## Reproducing

```sh
firmware/scripts/build_profiles.sh m17link-integration
cd firmware/_work/pr && python3 - build/m17link-m17link-integration <<'EOF'
import sys, glob; sys.path.insert(0, 'tools'); import i18n
used = {l.strip()[3:] for f in glob.glob(sys.argv[1] + '/**/*.tr', recursive=True) for l in open(f) if l.startswith('TR_')}
_, e = i18n.read_po('core/ui/lang/he.po'); po = {k: (s, fz) for k, _, s, fz in e}
app = [k for k in used if k in po]; tr = [k for k in app if po[k][0] and not po[k][1]]
print(len(used), 'used,', len(app), 'applicable,', len(tr), 'translated')
EOF
cmake --build build && (cd build && ctest -R "m17h_" --output-on-failure)
python3 -m pytest -q tests/sdk/test_m17h_diff.py
```
