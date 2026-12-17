# KI-14: Hebrew text in the incoming-message banner is unreadable (RC1)

**Status:** CONFIRMED by the operator on the radio (operator-reported, 2026-12-17). The root cause is identified by
SOURCE REVIEW and reproduced in the RC1 UI simulator (SIMULATION). **Not fixed.** RC1 (`1579c0e`, `9cccd8fc…`) stays
frozen.

## What the operator saw

When a Hebrew M17 message arrives, the notification on the home screen shows a row of placeholder characters
(reported as `************`). The same message opened from **M17 → Messages** shows the Hebrew text correctly. The
stored content is therefore intact.

## Two receive paths, two copies of the text

The RC1 image keeps two independent copies of every received M17 text message:

| Path | Where the text goes | Encoding kept | Who draws it |
|---|---|---|---|
| RadioFoundry inbox: `core/radio/radio_m17_msg_decode.c` → `radio_m17_inbox` → `ui_svc_m17_msg_get()` (`core/ui/ui_svc_m17_msg.c`) | `radio_m17_msg_decoded_t.text[144]` | **Display text: ASCII and Latin-1 only.** `radio_m17_msg_decode()` keeps a code point only if it is in 0x20–0x7E or 0xA0–0xFF, and writes `'?'` for anything else. The CJK pass-through (`CONFIG_LANG_ZH`) is off in RC1 | the **banner** (`ui_app.c`, `ui_app_tick()` → `banner(UI_BANNER_M17_MESSAGE, …, ui_message_scratch.text)` → `ui_draw_banner()` in `ui_screens.c`) |
| M17Link messenger: `m17link_rf.c` → `m17l_port_rx_packet()` → TNC → `m17l_msgr` | the messenger's own store, **UTF-8 as received** | UTF-8 | **M17 → Messages** and the E.3 home's message line (`m17l_home_e3.c`: `m17l_msgr_inbox_at()` → `m17h_utf8_to_display()` → the bidi layer) |

Every Hebrew letter (U+05D0–U+05EA) is outside Latin-1, so the banner's copy of "הכול תקין" is `???? ????`. The
banner draws exactly that text. Nothing in the banner path calls `m17h_utf8_to_display()` or the Hebrew face, and by
then there is no Hebrew left to draw.

**Simulator reproduction** (`uiSimRC1` at `1579c0e`, 240×320):
- `m17msg:N0CALL,????_????,0`, the text the radio's decoder produces, draws a banner reading `???? ????`.
- The same banner fed raw UTF-8 draws Hebrew letters. So the banner's renderer can draw Hebrew. The problem is the
  text it is given.

The simulator's `m17msg:` token writes straight into the inbox and bypasses `radio_m17_msg_decode()`. That is why no
simulator flow caught this.

**Open point.** The source and the simulator give `?` per letter, but the operator reported `*`. No code path in the
RC1 tree writes `*` for message text (searched: `core/`, `drivers/`, `boards/`). Either the reading of the small font
on the radio differs, or another path exists that this review did not find. A photo of the banner would settle it.
The fix below applies in both cases, because the banner's text source is wrong either way.

## Related findings (same path)

- **RTL.** The wrapping code in `ui_screens.c` already knows Hebrew words (`M17H_IN_WORD`, `para_level`). But no display conversion is applied, so
  even raw UTF-8 would be drawn without the M17Link display mapping used elsewhere.
- **Cut characters.** `banner()` copies with `strncpy` into 64 bytes. A UTF-8 text could be cut in the middle of a
  character. `m17h_utf8_to_display()` never cuts a character.
- **Title.** The title "Message from <call>" is ASCII and correct.

## Proposed fix (not implemented; for approval)

**Preferred (A): take the banner text from the M17Link messenger.** When `CONFIG_M17LINK_HEBREW` is on, the M17
branch of `ui_app_tick()` would use the messenger's newest received message instead of the RadioFoundry copy, when its
sender equals the caller and it arrived in the same tick window. The text goes through
`m17h_utf8_to_display(text, bn->text, sizeof bn->text)`, the conversion the inbox already uses. Otherwise it falls back
to the current text.

- **Code:** one small hook in the M17Link overlay (1500 or a new 1600). The upstream decoder is untouched.
- **Flash:** an estimated +150 to +400 B, mostly a call and a compare. Not measured.
- **Static RAM:** 0 B. It reuses `ui_st.banner.text[64]` and the existing `ui_message_scratch`.
- **UI stack:** must add no deep frame. The UI task has 640 B static free, exactly its floor
  ([STACK_REPORT.md](STACK_REPORT.md)). The conversion writes directly into the banner buffer, with no 64-byte local.
  The stack gate in CI checks this.
- **No new font or rendering dependency.** The Hebrew face (`m17h_font`) and the bidi layer are already linked.

**Alternative (B): keep two-byte UTF-8 for Hebrew in `radio_m17_msg_decode()`**, as the CJK branch keeps three bytes.
This changes the RadioFoundry inbox format (143 display bytes, read by RadioFoundry's own message screens), touches
the pinned upstream code and affects every consumer. Not recommended.

**Tests for the fix:**
- Make the simulator's `m17msg:` path go through `radio_m17_msg_decode()`, so the simulator stores what the radio
  stores.
- Add a uiSimRC1 flow: a Hebrew message arrives, the banner shows Hebrew, and **M17 → Messages** shows the same text.
- Add a 63-byte Hebrew text, to show it is never cut mid-character.
- Keep the stack gate and the size budget.

**Hardware check:** repeat the operator's Telegram → DM32 test with a Hebrew text and photograph the banner.
