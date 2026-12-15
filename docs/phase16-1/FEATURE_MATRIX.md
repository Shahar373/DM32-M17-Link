<!-- SPDX-License-Identifier: MIT -->
# Feature preservation matrix (Phase 16.1)

**Kind: STATIC ANALYSIS of the built images, plus HOST and SIMULATION evidence.** A linked function proves only that
the code is in the image. Whether it works on a radio is **NOT HARDWARE VERIFIED**.

- Machine-readable: [data/feature_matrix.json](data/feature_matrix.json), written by
  `python3 tools/firmware-validation/feature_matrix.py`. It exits with 1 if a mandatory feature is missing or an
  excluded one is linked.
- Images: the final matrix build of this branch (see [BUILD_MATRIX.md](BUILD_MATRIX.md)).
- `build_profiles.sh` also checks the lean set at every build (removed services absent, mandatory functions linked),
  the TX guard, the KISS TNC, `m17_csma` and `m17_stack`.

## 1. Mandatory features

| Feature | lean | lean-net | integration | daily | experimental | Behavior evidence |
|---|---|---|---|---|---|---|
| M17 voice (Codec 2 3200/1600) | ✔ | ✔ | ✔ | ✔ | ✔ | RadioFoundry host suite (M17 voice SIL) |
| M17 text messaging | ✔ | ✔ | ✔ | ✔ | ✔ | `m17lInputTest`; UI gallery 03, 04, 05, 07 |
| Delivery status and failure reasons | ✔ | ✔ | ✔ | ✔ | ✔ | `m17lReasonsHe`; UI gallery 08-11 |
| Message history (inbox, sent, conversations) | ✔ | ✔ | ✔ | ✔ | ✔ | UI gallery 04-06 (25-message inbox) |
| Hebrew UI, RTL text and input | ✔ | ✔ | ✔ | — ¹ | ✔ | UI gallery HE column; `m17lInputTest` |
| English UI | ✔ | ✔ | ✔ | ✔ ¹ | ✔ | UI gallery EN column |
| Location (GPS, M17 position) | ✔ | ✔ | ✔ | ✔ | ✔ | UI gallery 13, 14 |
| Analog VHF/UHF FM (CTCSS, DTMF) | ✔ | ✔ | ✔ | ✔ | ✔ | upstream host tests |
| Broadcast FM receive | ✔ | ✔ | ✔ | ✔ | ✔ | upstream host tests |
| Airband receive (TX refused) | ✔ | ✔ | ✔ | ✔ | ✔ | upstream host tests |
| DMR voice | ✔ | ✔ | ✔ | ✔ | ✔ | upstream host tests |
| DMR emergency | ✔ | ✔ | ✔ | ✔ | ✔ | upstream host tests |
| Crash capture and report | ✔ | ✔ | ✔ | ✔ | ✔ | upstream crash host tests |
| TX guard | ✔ | ✔ | ✔ | ✔ | ✔ | `build_profiles.sh` link check |
| Debug link diagnostics (`m17_rx`, `m17_csma`) | ✔ | ✔ | ✔ | ✔ | ✔ | `fwval.py simulate` |
| Task stack section `m17_stack` (new) | ✔ | ✔ | ✔ | ✔ | ✔ | `m17lStackViewTest`; `tests/firmware_validation` |
| Battery monitoring and warning | ✔ | ✔ | ✔ | ✔ | ✔ | UI gallery 12 |
| Settings store (unchanged layout and defaults) | ✔ | ✔ | ✔ | ✔ | ✔ | upstream settings host tests; no settings key changed in Phase 16.1 |

¹ `m17link-daily` is the English-only daily image (`firmware/profiles.md`). Its English text is compiled in, so it has
no language table. Hebrew starts with the integration UI switches.

## 2. Left out of the lean profiles (by design)

| Feature | lean | lean-net | integration | daily | experimental |
|---|---|---|---|---|---|
| Band scope | absent | absent | linked | linked | linked |
| Advanced DMR data (LRRP, ARS) | absent | absent | linked | linked | linked |
| Combined inbox (M17 + DMR) | absent | absent | linked | absent | linked |
| Web control, rigctl, SNMP, TFTP, mDNS | absent | absent | linked | linked | linked |
| Roaming tools | absent | absent | linked | linked | linked |
| PPP and TCP/IP | absent | **kept** (read-only HTTP status, one TCP connection) | linked | linked | linked |

## 3. Configuration compatibility

Phase 16.1 changed no settings key, no settings record layout, no codeplug format and no debug link command. It added
one view section, number 49. Its number is the next free one after `m17_csma` (48), and RadioFoundry's view table stays
without gaps. An older client that does not know `m17_stack` is not affected, because sections are requested by name.
