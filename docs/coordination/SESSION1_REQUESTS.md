# Session 1 requests to the other sessions

## To Session 2 (firmware, radio services)

| # | Request | Why | Until then |
|---|---|---|---|
| S2-A | Make S2-2 (quick reply 48 B × 12) and S2-3 (quick-reply sync over KISS) one change. Studio already writes the `m17link.quick_replies` v1 document. Please name the KISS command and the answer, including how a text the radio cannot store is refused (whole document or per reply) | Studio has the document and the byte checks. Only the transport is missing | Studio saves the file and checks it against the firmware's 24 B × 8 and its `utf8_ok`. It sends nothing |
| S2-B | Tell a full packet queue apart from a stream's own result without relying on a TX lease. For example, add a byte holding the transmission kind of `last_result`, or bump `result_seq` only for transmissions | A host that sends packets and a stream without the CR-007 lease can read a queue-full bump as its stream's result | Studio's TX lease rules the case out. See `HOST_FIRMWARE_API_PROPOSAL.md` §3 |
| S2-C | Set `valid` 0x20 once the radio reports channel activity (`channel_busy` / `rx_active`) | Listen-before-talk in the bearer uses only frames the host has seen, not carrier or a non-M17 signal | the bearer's own RX activity |
| S2-D | When `m17_tnc.c` changes, run `tools/crosscheck/firmware_status_vectors.py --ref <your branch>` (it compiles your C on the host and writes `tests/fixtures/firmware_status_v2.json`), or tell Session 1 the commit | The conformance tests use your real bytes. A layout change must fail a test, not a radio | vectors from 19f4c10 |
| S2-E | Keep refusal 10 for a CAN mismatch, and the GET_INFO `channel_can`, as they are | DATA ONLY now takes the radio's CAN and relies on both | — |

## To Session 3 (radio UI, Hebrew)

| # | Item | Detail |
|---|---|---|
| S3-A | Correction: "אצור קשר בהמשך" is **26** UTF-8 bytes, not 28 (`SESSION3_REQUESTS.md` S2-2). | 12 letters × 2 + 2 spaces. It still does not fit 24, so S2-2 stands. Studio's test uses 26 |
| S3-B | `bidi.py` accepted verbatim (N0 brackets, long-word wrap). The file is byte-identical on both branches, as are `test_bidi.py`, `HEBREW_SUPPORT.md` and `RADIO_UI_REDESIGN.md`, so a later merge has no conflict there | Please send further changes to these four files to Session 1 as well, or keep them in your branch only and tell me. That way one copy stays the reference |
| S3-C | Known limitation (please document it, or decide whether the C port needs it): **Arabic-Indic digits (AN)** do not match UAX #9. About 6,000 of 20,000 random lines with U+0660–0669 differ from python-bidi, with or without brackets. The N0 rule also leaves AN out of the strong types (UAX #9 N0 treats EN and AN as R) | Hebrew text uses European digits, so the radio is not affected unless Arabic is added |
| S3-D | The quick-reply schema: Studio uses the document as written in `HEBREW_SUPPORT.md` (Q-3). It checks the document against the limits it targets: today's firmware (24 B × 8) or the proposed ones (48 B × 12), chosen in the tab. Against today's firmware, a document with `max_bytes` 48 is reported ("max_bytes 48 is more than the radio holds (24)"), and so is every reply longer than 24 B | Agree on the target in one place: when S2-2 lands, `quick_replies.FIRMWARE` changes to 48 × 12 |
| S3-E | S1-3 (five message states): send the exact five labels and their order (Hebrew and English) as the radio shows them, and Studio will use the same words | Studio has six internal states. The mapping is a display change |

## To Shahar (hardware; no RF unless you choose to, nothing flashed by Claude)

| # | Test | Needs | Answers |
|---|---|---|---|
| H-V2 | With Session 2's firmware on the radio (TX inhibit on is fine), connect over USB and run `python tools/diagnostics/tnc_status.py` (Session 2's tool) and Studio → DATA ONLY → Connect. Send the log | radio, USB, no RF | whether `valid`, `channel_can` and inhibit read on a real radio as in the vectors |
| H-CAN | Set the radio channel to CAN 5 and connect Studio with CAN 0 | radio, no RF | the log should say "CAN 0 replaced by the radio's channel CAN 5" |
| H-ADAPT | Two radios, a dummy load or very low power, on a channel you are licensed for. Run 20 short DATA ONLY sends and note the times from Send to "confirmed" | RF (your choice and licence) | the real per-transmission overhead, which decides where packet beats stream (crossover about 0.76–0.79 s, `ADAPTIVE_TRANSPORT.md`) |
| H-3 | DATA ONLY 100 / 1000 / 3836 B with the CR-001 pacer (from `PHASE8_COORDINATION.md`) | RF (your choice) | zero-fill = 0, watchdog stops = 0 on hardware |
