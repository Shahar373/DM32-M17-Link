# KI-14: an M17 message is announced and stored twice, and the copy outside M17Link loses its Hebrew (RC1)

**Status:** CONFIRMED by the operator on the radio (operator-reported, 2026-12-17), with a **corrected observation**
(below). Root cause re-assessed by SOURCE REVIEW and SIMULATION. **Fix implemented on a post-RC1 branch** behind
`CONFIG_M17LINK_OWN_M17_INBOX` (overlay 1600, profile `m17link-preview-next`): HOST and SIMULATION verified, **not
verified on hardware**. RC1 (`1579c0e`, `9cccd8fc…`) and the `m17link-preview` profile are unchanged.

## What the operator saw (corrected 2026-12-17)

The first report said the home-screen notification showed `************` for a Hebrew M17 message. On re-examining
the radio, the operator places that notification in the **DMR messaging interface**, not in M17Link's own messaging
screens. **M17 → Messages shows the Hebrew correctly.**

The first analysis (kept below under "Superseded analysis") assumed one banner with a bad text source. The corrected
observation shows a wider problem: the message reaches the user through a second, non-M17Link messaging system.

## Root cause: two independent systems process each received M17 message

`core/m17/m17_air.c` hands every received M17 packet to both of them. Nothing ties them together.

| | (a) RadioFoundry shared inbox | (b) M17Link messenger |
|---|---|---|
| Entry | `radio_m17.c` `rx_packet` → `radio_m17_msg_decode()` → `radio_m17_msg_store_add()` | `m17_air.c` `m17link_tap_packet()` → apps `deliver_pkt` → `m17l_msgr_rx_sms()` |
| Text kept | **Latin-1 only.** Every code point outside 0x20–0x7E and 0xA0–0xFF becomes `?` | UTF-8 as received |
| Notification | `ui_app_tick()` banner `UI_BANNER_M17_MESSAGE` with the `?` text | `ui_m17a_tick()` toast "Message from X" (a second notification) |
| Where "Open" leads | RadioFoundry's **Messages** screen. That screen is shared by DMR and M17 (`ui_msg_t.via`) and the M17 hub row labels it **"DMR messages"** | **M17 → Messages** (`m17h_utf8_to_display()`, Hebrew correct) |
| Unread count | status-bar envelope and the "DMR messages N new" row | M17Link's own unread |

Answers to the questions in the correction:

1. **Why an M17 message appears in the DMR messaging interface.** RadioFoundry's inbox is not DMR-only. It is one
   store and one screen for DMR SMS and M17 SMS. The M17 hub (M17Link) calls that screen "DMR messages", because DMR
   is what users go there for. So the M17 copy lands in what the operator sees as the DMR inbox.
2. **Shared inbox.** Yes. `radio_m17_inbox` feeds the same Messages screen and the same unread count as DMR SMS.
3. **Processed twice.** Yes, by (a) and (b) above, independently.
4. **Origin of the placeholders.** The copy in (a) is decoded by RadioFoundry's Latin-1 decoder, so Hebrew is `?` in
   the store, the banner and the shared Messages screen alike. It is not a renderer fault: the text is lost at decode.
5. **Exclude M17 messages from the legacy inbox.** Yes, when M17Link is built with its own messenger and menu: it
   already keeps every received M17 SMS.
6. **M17Link owns the notification.** Yes. It holds the UTF-8 text and the Hebrew display path.

**`*` versus `?` (open).** The source and the simulator give `?` per Hebrew letter, also with the UI in Hebrew. No code
path in the RC1 tree writes `*` for message text (searched: `core/`, `drivers/`, `boards/`, the M17Link sources). The
`*` on the radio is **not explained**. Possible reasons, none confirmed: how the small font's `?` reads on the display,
or the installed image differs from the RC1 image (the read-back check is still pending). **A photo of the
notification and of the Messages entry would settle it.** The fix removes the copy in (a) whatever its rendering.

## Fix (post-RC1, `CONFIG_M17LINK_OWN_M17_INBOX`)

Overlay `firmware/overlays/1600-m17link-own-m17-inbox.patch` and `firmware/rf_tree/core/m17link/m17link_ui.c`. The
switch needs `CONFIG_M17LINK_APPS` and `CONFIG_M17LINK_MENU` (a `#error` enforces it). Off by default: every
existing profile, RC1 included, builds an identical image.

- `radio_m17.c`: an admitted M17 SMS is **not stored** in RadioFoundry's inbox. The packet receive counter still
  advances. DMR SMS is untouched.
- M17Link raises **one** notification for each new message (`UI_BANNER_M17L_MESSAGE`): title "Message from <call>",
  text through `m17h_utf8_to_display()` (Hebrew, RTL, never cut mid-character). It replaces M17Link's own toast, so
  there is one notification, not two.
- Rapid messages: each new message replaces the shown banner, so the banner always matches the newest message, and
  "Open" opens exactly that message (by its M17Link local number) in **M17 → Messages**, marked read.
- Notification settings (`NOTICE(NT_MSG, peer)`, message tone, vibration) apply as before.
- Unread: the envelope counts M17Link's unread; the "DMR messages" hub row no longer counts M17 messages.
- DMR messaging is unchanged: DMR SMS still go to the Messages screen with their own banner.

**Costs** (`m17link-preview-next` against `m17link-preview`, BUILD_VERIFIED): flash **+64 B** (697,420 vs 697,356),
static RAM **+0 B** (175,888), static stack free unchanged in every task (UI 640 B). Stack gate passes.

**Tests** (HOST, SIMULATION):
- `uiSimNext` (`make -C tests/host run-m17l-next`, in CI): seven flows. Hebrew banner and Hebrew in the opened
  message; two rapid messages from one peer and from two peers (newest shown, newest opened); DMR inbox holds DMR
  only; the hub "DMR messages" row shows no M17 count; a DMR banner still opens the DMR message; an English message.
  The simulator's `m17msg:` token now goes through M17Link's SMS receive path in this build.
- The RF host suite, `run-ui`, `run-m17l-rc1` (RC1 behavior unchanged), the stack gate and `tests/preview`
  (`m17link-preview` unchanged; `-next` = Preview + exactly this switch).

**Hardware check (operator, not done):** install a `m17link-preview-next` image, send a Hebrew message from Telegram,
photograph the notification, press Open, and confirm the DMR Messages screen has no new entry. Send a DMR SMS and
confirm it still arrives in the DMR Messages screen.

## Superseded analysis (first report, kept for the record)

This section assumed the notification was a single banner whose text came from the wrong copy. Its "Fix A" (take the
banner text from the messenger) would have left the duplicate inbox entry and the duplicate notification.

### Two receive paths, two copies of the text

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

### Related findings (same path)

- **RTL.** The wrapping code in `ui_screens.c` already knows Hebrew words (`M17H_IN_WORD`, `para_level`). But no display conversion is applied, so
  even raw UTF-8 would be drawn without the M17Link display mapping used elsewhere.
- **Cut characters.** `banner()` copies with `strncpy` into 64 bytes. A UTF-8 text could be cut in the middle of a
  character. `m17h_utf8_to_display()` never cuts a character.
- **Title.** The title "Message from <call>" is ASCII and correct.

### Proposed fix (superseded, not implemented)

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
