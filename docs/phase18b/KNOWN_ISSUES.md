# Phase 18B known issues

These continue Phase 18A's list ([../phase18a/KNOWN_ISSUES.md](../phase18a/KNOWN_ISSUES.md)).

18A issues closed or changed by 18B:

| 18A | Status after 18B |
|---|---|
| K1 no physical area approved | **Still open.** RESERVED_SPACE_AUDIT confirms no reserved range is free; the ranked strategies need upstream changes |
| K2 NOP unknown | **Narrowed.** None of the 7 datasheets gives a limit; Puya recommends one program per page; bytes are never programmed twice (measured: 0 in every 18B run). Moved to K18B-1 |
| K3 / K4 mount time and scans | **Quantified** to 1 MiB (PERFORMANCE): linear; recommend ≤ 256 KiB or a RAM index |
| K5 foreground GC | Still open; worst add 869 ms at 256 KiB (estimated) |
| K6 stack 1.7 KB | **Reduced** to 1.22 KB (MEMORY_BUDGET); m17a paths up to about 1.9 KB |
| K12 Windows launcher not run | Still open for the 18B launchers (K18B-7) |

## New in 18B

| # | Issue | Effect | Next step | Label |
|---|---|---|---|---|
| K18B-1 | **Many programs of one page, each byte once** is undocumented for every accepted part. Measured: up to 29 programs per page between erases in the endurance runs; no byte programmed twice without power cuts | A part that tolerates only one program per page could disturb neighbouring bytes | Puya application note (IR-18B-6); bench test H-18B-2; fallback single-program record mode, about 3× less capacity for short texts (PERFORMANCE 5), designed not implemented | SIMULATION + DATASHEET |
| K18B-2 | **Lookups scan the area:** a read takes 50 ms at 256 KiB and 199 ms at 1 MiB; mount takes 0.3 s at 256 KiB and 2.9 s at 1 MiB (estimated) | Sluggish UI on large areas | 256 KiB first; a RAM index (≈ 6 B per message) before going larger | SIMULATION (estimate) |
| K18B-3 | **Full-store stall:** when a store is completely full of live data, one write can trigger many GC passes (a 64 KiB voice-filled test: 47 GC runs, about 3.5 s estimated) before it returns `FULL` | Long stall at the moment the user hits "storage full" | Check quota and free space before writing (m17a does for voice through `voice_make_room`); cap GC passes per call | SIMULATION |
| K18B-4 | **Multi-record operations are not atomic** (mark a conversation read, delete a conversation, save several preference groups): a cut leaves some records old, some new | Valid but mixed state; the user repeats the action | Accept (all states valid, tested), or add a transaction record later | SIMULATION |
| K18B-5 | **`m17a_conv_list` stack:** about 1.6–1.9 KB estimated, because its callback decodes a full message | Close to the 18A worst path | Decode only the header fields needed | BUILD (estimate) |
| K18B-6 | **The Phase 19A conversation image keeps no time stamps**; after a restart the order is the image order, not time | Order is preserved but cannot be re-sorted by time | Session 2: adopt m17a (time + quality per message), or add a time field to the image | SIMULATION |
| K18B-7 | The **18B Windows launchers** (`INSTALL_STORAGE_TOOLS.bat`, `ANALYZE_BACKUP.bat`, `COMPARE_BACKUPS.bat`, `OPEN_STORAGE_REPORT.bat`, `TEST_STORAGE_TOOLS.bat`, `RUN_MESSENGER_DEMO.bat`) were **not run on Windows**. Their text is tested (CRLF, UTF-8 code page, quoting); the Python and Linux launchers were run | A Windows quirk could remain | Owner runs `TEST_STORAGE_TOOLS.bat` first (REPORT_HE) | SYNTHETIC |
| K18B-8 | **A real backup was not available** in this session; the analyzer v2 was tested only on synthetic images | Real images may show structures the heuristics misclassify | Owner runs it locally; reports stay local | SYNTHETIC |
| K18B-9 | **W25Q128JV-IM/JM (JEDEC EF 70 18)** is not in `board.toml`'s accepted list | A radio with that variant fails the identity check | IR-18B-5 | DATASHEET |
| K18B-10 | **Staging and the native megabyte:** if upstream gives DM32 a TFTP/CPS-fast staging area, the natural place is 0xF00000, which is also the native codeplug | Strategy rank 2 may disappear | IR-18B-3 | STATIC ANALYSIS |
| K18B-11 | **Device times are estimates** from typical datasheet values; worst-case erase is 400–500 ms, against 45 ms typical | Worst latencies can be up to 9× longer on a slow part | Bench H-18B-4 | SIMULATION |
| K18B-12 | **Hebrew report text** was written by the session, not reviewed by a native speaker | Wording | Owner review | – |
| K18B-13 | Branch: `feature/storage-integration`, as the brief asked | – | – | – |
| K18B-14 | **Re-programming after a cut that changed nothing:** a program cut before it changes a bit leaves bytes that read erased, and the store writes them again (292 bytes in 15 programs over 43,050 cuts; 0 without cuts) | A cell with a partial charge from the interrupted program could read wrong after the second program | Bench H-18B-3; if it matters, skip to the next page at mount (≤ 255 B per restart) and past a torn record's stated length (ENDURANCE 3) | SIMULATION |
| K18B-15 | **18A launcher merged:** the 18A `analyze_backup.bat` and the 18B `ANALYZE_BACKUP.bat` are one file name on Windows (a zip of the tree failed to extract). The 18A file was removed and `ANALYZE_BACKUP.bat` keeps its contract: exit 2 with no file when `M17_NOPAUSE` is set, exit 1 on failure, report in `m17link-storage-report` next to the backup, two files compare. The 18A docs still name the lower-case file; on Windows that name opens the same file | 18A guide text differs in case only | A test fails if two tool file names collide ignoring case | HOST |

## Defects found and fixed in 18B

These are seven store and contract defects, D1–D7: id wrap, conversation id reuse, voice floor wrap, no-free-sector
FULL, wear-levelling FULL, delete-before-floor, and torn-sector wedging. Details and regression tests are in
[RECOVERY_TESTS.md](RECOVERY_TESTS.md) section 3. None is known open.
