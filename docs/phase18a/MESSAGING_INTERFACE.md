# Phase 18A: storage interface proposed for Phase 19A (messaging UI)

**Status: PROPOSAL.** The functions exist in `research/storage/lib/m17s_model.h` and are tested in SIMULATION. Session 2
owns the messaging UI and decides whether to adopt them; nothing in `firmware/` calls them. Version of this contract:
`m17m@0.1` (research; may change before integration).

## 1. Ownership

| Layer | Owner | Notes |
|---|---|---|
| `m17m_*` data model | this research (Phase 18A); later the integrating session | the only layer the UI calls |
| `m17s_*` container | this research | the UI never calls it directly |
| `m17s_dev_t` flash shim | a future integration, with RadioFoundry agreement | not written; needs an approved area |
| Physical area | owner + RadioFoundry | none approved ([FLASH_OWNERSHIP.md](FLASH_OWNERSHIP.md)) |

## 2. Calls for the UI

```c
/* boot (once, in the storage task, after the flash driver is up) */
int m17s_mount(m17s_t *s, const m17s_dev_t *dev, const m17s_cfg_t *cfg);   /* FOREIGN/NEWER: show "storage unavailable" */
int m17m_open(m17m_t *m, m17s_t *s);         /* writes nothing, scans nothing; sharing OFF */
int m17m_held_count(m17m_t *m);              /* on demand (not at boot): messages now HELD, for a "not sent" notice */

/* messages */
int m17m_msg_add(m17m_t *m, m17m_msg_t *msg);                  /* assigns msg->id; retention may delete the oldest non-favourite */
int m17m_msg_get(m17m_t *m, uint32_t id, m17m_msg_t *out);    /* PENDING from an earlier session reads as HELD */
int m17m_msg_set_state(m17m_t *m, uint32_t id, uint8_t state);/* SENT, DELIVERED, FAILED, UNKNOWN: one small record */
int m17m_msg_set_flags(m17m_t *m, uint32_t id, uint8_t set, uint8_t clear);   /* read, favourite */
int m17m_msg_del(m17m_t *m, uint32_t id);
int m17m_msg_list(m17m_t *m, uint32_t before_id, uint32_t *ids, int max);     /* newest first, paged */
int m17m_msg_count(m17m_t *m);

/* drafts, quick replies, aliases, conversations, settings, location, voice */
int m17m_draft_put/get/del(...);   int m17m_quick_put/get/del(...);   int m17m_alias_put/find/del(...);
int m17m_conv_put/get(...);        int m17m_set_get/put/u8(...);
void m17m_loc_sharing(m17m_t *m, bool on);  /* RAM only */
int m17m_loc_consent(m17m_t *m, bool on);   /* off deletes the history */
int m17m_voice_begin/append/commit/get(...);/* Session 3 provides Codec 2 frames; storage only stores bytes */

/* text helpers */
bool m17m_utf8_valid(const char *s, uint32_t len);
uint32_t m17m_utf8_sanitize(const uint8_t *in, uint32_t len, char *out, uint32_t cap, uint8_t *flags);
```

## 3. Rules the UI must keep

1. **Never resend a HELD message by itself.** HELD means it was queued when power went; sending again needs the
   user's new action (UI: "Not sent: send again?").
2. **Never write location sharing, transmit arming or keys** through settings: those tags are refused (`M17S_ERR_INVAL`).
3. **Call storage from one task only.** The library is not reentrant. A write may run garbage collection (estimated
   device worst cases in [STRESS_TESTS.md](STRESS_TESTS.md)); call `m17s_gc_step` in idle time so the UI path rarely
   pays for it, and never from the audio path.
4. **Show storage errors plainly:** FULL ("storage full: delete messages"), QUOTA (handled by retention for messages;
   for drafts/quick replies "limit reached"), FOREIGN/NEWER ("storage belongs to other firmware: read only").
5. **Text in, UTF-8 out:** validate or sanitise before `msg_add`; show `F_CUT`/`F_SANITIZED` with a small mark.
6. **Ordering:** by id (always grows). Time may be unknown (`M17M_TIME_UNKNOWN`); show "time unknown".

## 4. Mapping from today's firmware structures

| Phase 16/17 structure | Here |
|---|---|
| `m17l_msgr` inbox/sent arrays (RAM, `M17L_APPS_NO_PERSIST=1`) | MSG + DLV records, paged by `msg_list` |
| `m17l_quick` quick messages | QUICK records |
| `m17l_settings` TLV image ("M17S") | SET groups (the same never-kept rule; tags renumbered per group) |
| text limit 80 (160 with MSG_LONG) | up to 255 bytes; the UI keeps its own limit |
| `m17l_vmsg` voice messages | VOICE blobs (Codec 2 1600: 200 B/s) |

## 5. Memory the caller provides

`m17s_t` (12 B per sector + about 300 B), `m17m_t` (32 B), a work buffer of at least 512 B (1–4 KB recommended), one
`m17m_msg_t` (296 B) per message in hand, and the stack of the storage task ([MEMORY_BUDGET.md](MEMORY_BUDGET.md)).
