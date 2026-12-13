# Quick reply backend (`m17link.quick_replies` v1)

Owner: Session 2 (firmware). Consumers: Session 3 (radio UI), Session 1 (Studio, host SDK). Status: the firmware store,
the compact record codec and the desktop converter are implemented and tested on hosts. **The transport over the
host link is a proposal (section 5), not implemented**: it adds KISS control opcodes and needs a decision.

## 1. Two formats, one meaning

| | Desktop interchange | Radio |
|---|---|---|
| Format | JSON, `m17link.quick_replies` v1 (HEBREW_SUPPORT.md Q-3) | compact binary record (`firmware/apps/m17l_quick.h`) |
| Where | Studio files, the host SDK | over the host link, and the messenger's own quick list |
| Parser | any JSON library | ~150 lines of C, no JSON parser in the firmware |
| Converter | `tools/quick_replies.py` (`to-record`, `to-json`, `check`) | `m17l_quick_encode` / `_check` / `_apply` |

The radio has **no second store**: the record is applied to `m17l_msgr_t.quick[]` / `quick_id[]`, which the
messenger's versioned save image already holds (image v2 when ids or sizes are not the defaults:
EXTENDED_MESSAGE_MEMORY.md).

## 2. Record layout

```
0  'Q' 'R'                    magic
2  version                    1
3  count                      0..32 replies follow
4  max_bytes                  GET: this radio's limit per text. SET: the writer's (informational)
5  slots                      GET: this radio's slot count. SET: 0
6  count x { id, len, text }  id 1..99, unique; len 1..255; UTF-8, no NUL; list order = display order
.. CRC-16/CCITT-FALSE         over everything before it, big-endian (check value 0x29B1)
```

Largest record: default radio 8 × (2 + 24) + 8 = 216 B; `m17link-msg-long` 12 × (2 + 48) + 8 = 608 B.

## 3. Rules (identical in C and Python; tests check both against the same bytes)

- A record is applied **whole or not at all**. Refusals (`m17l_quick_status_t` / `QuickError.code`): `format`
  (layout, trailing bytes), `crc`, `version` (a higher version is refused, never guessed at), `count` (more replies
  than the radio's slots), `long` (a text over the radio's `max_bytes`: **never cut**), `text` (empty, invalid UTF-8,
  C0/DEL/C1 control characters, bidi marks ALM/LRM/RLM/LRE…RLO/LRI…PDI), `id` (0 or over 99), `dup_id`.
- NFC is checked by the desktop converter only (the firmware has no Unicode tables). A record from elsewhere that is
  not NFC is stored as sent.
- `max_bytes` counts UTF-8 bytes, not characters: a Hebrew letter is 2 bytes, so 24 bytes hold 12 letters.
- Ids are stable: a reply keeps its id when Studio reorders the list; slot order is the display order.
- An empty list (count 0) empties every slot. Restore defaults is a separate operation
  (`m17l_msgr_quick_defaults`: the eight built-in replies, ids 1..8).

## 4. Firmware API

For Session 3 (radio UI, UI task):

```c
bool    m17l_msgr_set_quick(m17l_msgr_t *m, unsigned i, const char *text); // "" empties; keeps or assigns the id
uint8_t m17l_msgr_quick_id(const m17l_msgr_t *m, unsigned i);              // 0: empty slot
void    m17l_msgr_quick_defaults(m17l_msgr_t *m);
bool    m17l_quick_text_ok(const char *t, size_t n, size_t max);          // the rules above, for an editor
```

For the transport (any caller that runs on the UI task, where the messenger runs):

```c
size_t              m17l_quick_encode(const m17l_msgr_t *m, uint8_t *out, size_t cap);   // GET
m17l_quick_status_t m17l_quick_check(const uint8_t *rec, size_t len);
m17l_quick_status_t m17l_quick_apply(m17l_msgr_t *m, const uint8_t *rec, size_t len);    // SET
```

`m17l_quick_apply` validates in one pass and writes in a second, with no copy of the table (the UI task has about
400 B of stack margin).

## 5. Transport: QR_GET / QR_SET (implemented in Phase 9.5)

The protocol is in docs/protocol/KISS_INTERFACE.md section 2.3. Opcodes 0x08 and 0x09, capability bit 9.

- `firmware/apps/m17l_qsync.[ch]`: a one-slot exchange between the host task (TNC) and the UI task (messenger).
  The host task checks a SET whole and copies it in. The UI task applies it with `m17l_quick_apply` on its next
  tick, then encodes the list back as the snapshot QR_GET reads. Local edits on the radio move
  `m17l_msgr_t.quick_gen`, so the snapshot follows them too. No task writes `m17l_msgr_t` across tasks.
- Locking: on the radio the binding (`m17l_rf_glue.c`) uses a critical section for the exchange's state changes
  only. The task that takes the slot (HOST_READ, HOST_WRITE or BUILD) copies or encodes with interrupts enabled.
- RAM: the exchange holds one record, plus a host-task output buffer of the same size:
  2 × 220 B in the default build and 2 × 612 B with msg-long (sizes include the 4-byte answer header).
- Volatile: the messenger keeps its list in RAM, and nothing is written to flash, so flag PERSISTENT is 0. A
  power cycle brings back the defaults. Persistence needs an approved flash region (none is approved).
- Not over RF. A SET never keys the transmitter and is accepted with TX inhibited.
- Legacy firmware answers `ERR_UNKNOWN_OPCODE`, and Studio says the radio's firmware cannot exchange quick replies.
- Host side: `KissClient.quick_replies_get()` and `quick_replies_set(doc)` (validates against the limits the
  radio reports, sends, waits for set_seq, compares the readback). Studio's Quick replies tab has Read from radio
  and Write to radio. `peer_sim.RadioConfig(quick_replies=True)` is the simulator.

## 6. Tests

- `tests/unit/test_m17l_apps.c` (`test_quick`, default and long builds): CRC check value; defaults round trip; Hebrew
  replies with ids out of order; a record byte-identical to the Python converter's; lowest free id; every refusal
  leaves the list unchanged; exactly `max_bytes` fits, one more is refused; count limit; empty list; restore defaults.
- `tests/unit/test_m17l_apps.c` `test_qsync` (both builds): no snapshot before the UI task runs; snapshot equals the
  encoder; refused SET changes nothing; accepted SET is pending, then applied; second SET while pending is busy;
  the host task never writes the messenger; local edits refresh the snapshot; count limit; sequence wrap; the lock
  is never nested or left held. `m17l_msgr_quick_move` and `m17l_msgr_quick_delete` keep ids with texts
  (`test_phase9_quick`).
- `tests/unit/test_tnc.c` `test_quick_sync`: unknown opcode without the callbacks or the capability; a 612-byte
  answer with FEND/FESC bytes passes unchanged; bad length; busy; refusal status; the next opcode is unknown; no
  arming or keying.
- `tests/sdk/test_quick_sync.py`: protocol ids against the C headers; SDK record bytes equal tools/ and the C
  vector; `check_record` mirrors `m17l_quick_check`; the simulator and `KissClient.quick_replies_set` (readback,
  volatile, refused before sending, 12 × 48 radio, busy, not applied in time, empty list, legacy firmware).
- `tests/integration/test_files_studio.py`: Studio reads and writes the simulated radio.
- `tests/tools/test_quick_replies.py` (18 tests): the same record bytes, round trip, GET limits, every refusal code,
  NFC, bool ids, unknown keys ignored, CRC and truncated records, the command line.
