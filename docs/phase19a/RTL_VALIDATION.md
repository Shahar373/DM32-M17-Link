# Phase 19A: Hebrew and right-to-left validation (19A.7)

**SIMULATION and HOST.** The radio's own drawing code (gfx, the bidi reordering in `m17h_text`) ran in the host
simulator. The layout check (`expect:m17a_layout=0`) looks for text over text, text outside the screen, and two texts
with no space between them. It ran after every flow and every gallery screen, in English and in Hebrew.

## Storage order

- **Text is stored in logical order:** UTF-8 as typed or as received. The store, the save image, search and the host
  sync all see logical text.
- **Reordering happens only when drawing.** `TO_DISPLAY` converts to display text, and `gfx_text` reorders each line
  by its paragraph level.
- **Phase 19A adds no second copy** in visual order. `m17l_conv` works on logical text only (HOST tests:
  search for Hebrew, and maximum Hebrew text).

## Screen direction

- **Lists** (the framework's) mirror their rows in Hebrew.
- **The Phase 19A screens that draw themselves mirror on their own** (`v2_x`):
  - Chats: name and preview on the right, age and pill on the left.
  - Chat: received bubbles on the right, mine on the left.
  - Message information: label on the right, value to its left, with a gap.
- **Hebrew paragraphs are right-aligned** inside a bubble and on the information page, using the paragraph's own
  level (`m17h_disp_level`). An English paragraph inside a Hebrew UI stays left-aligned.

## Cases (each checked in EN and HE UI: the chat and the information page, layout clean)

| Flow | Text (logical) | Result |
|---|---|---|
| `rtl-numbers` | נפגשים ב-08:30 בשער 3, קומה 2 | pass |
| `rtl-parentheses` | (גבעה 3) ליד הגשר [צפון] | pass, the brackets mirror |
| `rtl-english-first` | OK קיבלתי, thanks | pass, LTR paragraph (first strong letter) |
| `rtl-punctuation-first` | ...בדרך! עוד 5 דקות? | pass |
| `rtl-callsign-inside` | שלח ל-4X1ABC את המיקום | pass, the callsign stays in one piece |
| `rtl-final-letters` | שלום ומזל טוב לכולם ץ ך ף | pass |
| `rtl-unsupported` | 👍 תודה ✓ | pass, the missing glyphs draw as `?` |
| `rtl-hebrew-only-long` | הודעה ארוכה בעברית שממלאת את הבועה | pass, wraps in the bubble |
| gallery `16-info-long` | פגישה בשער 3 בשעה 08:30, להביא סוללה. Meeting at gate 3 (78 B) | pass; the English tail wraps to its own lines |
| gallery `10-chat-mixed` | הגעתי לנקודה, ממתין ליד השער / Meeting at 08:30 (גבעה 3) | pass |
| `names` / `06-chats-five` | contact "Paddy" with callsign MM9PDY in a Hebrew row | pass |
| themes | light and high contrast, Hebrew, Chats and Chat | pass |

## What the layout check found, and what was fixed

1. The Chats header was too wide with the longest filter name ("Not sent or unknown (0), unread 3") in English. It is
   now shortened to the screen.
2. In Hebrew, "אני:" touched the preview (the prefix's space is not drawn at the end of a right-to-left run). A
   3-pixel gap was added.
3. In Hebrew, a label touched its value on the information page. The leading space is now trimmed and a
   character-wide gap added.

All three are now covered by the flows.

## Not covered

- Arabic and other RTL scripts: no font, and none is claimed.
- Bidi isolation of a callsign inside a Hebrew sentence beyond what the shared bidi code does: that code is
  unchanged, and the result looked right in every case above.
- Real hardware rendering (the DM-32's panel and font scaling): **not verified**.
