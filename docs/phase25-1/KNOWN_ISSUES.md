# Phase 25.1: known issues

Issues found or confirmed during the integration that remain open. Earlier phases' known issues stay in their own
registers and in [the central register](../development/INTEGRATION_REQUESTS.md).

| ID | Area | Issue | Effect | Evidence | Tracked by |
|---|---|---|---|---|---|
| KI-25.1-1 | Home E/E.3 | "Last heard" counts only status, location, battery and telemetry reports, not texts or voice calls; a screen can show "Nobody yet" beside "12 new" messages | misleading on the main screen | SIMULATION (gallery `h08_incoming`), SOURCE REVIEW | owner/UI decision: rename the row or feed it from the call source |
| KI-25.1-2 | Home E.3 | in Hebrew the VFO name row stays left-aligned; the "TX" meter label is not translated; the codec chip shows the radio's TX codec, not the received stream's | cosmetic / mildly misleading | SIMULATION | E.3 owner |
| KI-25.1-3 | Home E.3 | long channel names are cut at 16 characters without an ellipsis | the operator cannot tell a name was cut | SIMULATION (`h18_long_name`) | E.3 owner |
| KI-25.1-4 | Messenger V2 (Hebrew) | in the Everyone conversation the sender label follows the text without a space in Hebrew ("Copy all4Z5XYZ:") | readability | SIMULATION (gallery `m_*` Hebrew) | messenger owner |
| KI-25.1-5 | Messenger V2 (Hebrew search) | in RTL search results the ellipsis of a truncated Latin run is drawn on the left | cosmetic | SIMULATION (`search_1` sheet) | messenger owner |
| KI-25.1-6 | 19B adapter | `favclr_t.drop[16]` clears at most 16 stale favorites per save; more converge over later saves | slow cleanup only, no data loss | SOURCE REVIEW | messenger owner |
| KI-25.1-7 | Storage 18A/18B | the record sequence number can wrap (2^32 writes or a forged CRC-valid header), after which reads can return stale data | data error after a very long life or a crafted image | SIMULATION (`seqwrap.c`, 3185 wrong reads from 0xFFFFFFF0) | IR-25.1-S1 |
| KI-25.1-8 | Storage contract | the 19B adapter writes messages and conversations through m17m directly, not through `m17a_*`; the shared numbers are checked at compile time and the m17a reader opens its store in tests, but there are still two writers | a future contract change must be made in two places | SOURCE REVIEW, HOST | IR-25.1-S2 |
| KI-25.1-9 | Storage contract | a store written under m17a@1.0 with a station at conversation id 1 or 2 is read as Everyone/unknown under 1.1 | wrong grouping after an upgrade | SOURCE REVIEW (no 1.0 store exists outside simulation) | IR-25.1-S3 |
| KI-25.1-10 | Audio 1600 | the start-up click (−30.7 dBFS in the first 40 ms) comes from the c2x1600 encoder's all-zero first frame; whether the radio transmits that frame is not known | audible click at the start of a 1600 over, possibly also on other receivers | HOST (`click_probe.c`); TX path NOT VERIFIED | IR-25.1-A1 |
| KI-25.1-11 | Storage endurance | the full 500k campaign ran once on this host (see [STORAGE_INTEGRATION.md](STORAGE_INTEGRATION.md)); the weekly long CI job is still the only place it repeats | one run is one seed | SIMULATION | – |
| KI-25.1-12 | Hardware | nothing in Phase 25.1 ran on a radio, an SDR, a Pi or a Windows laptop | all hardware rows NOT VERIFIED | – | [HARDWARE_VALIDATION_PLAN.md](HARDWARE_VALIDATION_PLAN.md) |

Fixed in Phase 25.1 (for reference): H1 typed frequency hidden during RX, H3 "(status)" untranslated, M1–M4
messenger adapter defects, S1 double scan, S2 quadratic endurance harness, S4 adapter/contract conflict, S5 type
0x60, S6 launcher case, A4 size asserts, the `tests/home-e3` silent skip, the 22A encoder-equality sentence.
Details in [PR_REVIEW.md](PR_REVIEW.md).
