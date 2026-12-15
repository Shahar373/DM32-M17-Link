# Phase 19A: conversation list design concepts (19A.8)

Three designs were considered for the Chats list at 240x320, small font (16 px rows plus spacing). **B is
implemented.** A and C are concepts only. Their images in the gallery (`concept-A.png`, `concept-C.png`) are drawn
with PIL, carry "CONCEPT: NOT IMPLEMENTED" on the image, and are not the radio UI.

| | A: single line | **B: two lines (implemented)** | C: focused row expands |
|---|---|---|---|
| Row | name, preview and state on one 20 px line | name and age / preview and pill or state, 2 x 16 + 6 px | others one line; the focused row 3 lines |
| Rows visible (240x320, under the header) | 11 | **6** | 1 expanded + 8 |
| Readability | the preview is cut to about 12 characters and the name to 9; Hebrew names and previews compete for one line | **the name and the preview each get the full width**; the age and pill stay at the edge | good for the focused row only |
| Navigation | the most rows per screen; less context per row | **predictable**: every row the same height, the focus moves by one row | rows jump when the focus moves (the list reflows on every key) |
| Hebrew | two runs of different direction on one line, harder to keep apart | **one run per line**: the name line and the preview line each mirror on their own | as B for the focused row |
| Delivery state | an abbreviated word | **mark + word** ("→ sent", "! failed") | as B |
| Render cost (per redraw) | list + 11 summaries | **list + 6 summaries** (3.4 µs HOST x86 at 20 conversations) | list + 9 summaries, plus layout of variable heights |
| Memory | as B | **static row arrays: 20 B + 106 B state + 200 B name cache** | plus the heights of each row |
| Accessibility (P5: color carries meaning only with a word) | the word must be cut | words fit | words fit |

## Decision

B gives the most readable rows within the DM-32's 240 pixels, keeps one direction per line (which matters for mixed
Hebrew and English), and keeps a fixed row height for the keypad. A suits a larger inbox than the store holds (20
conversations at most). C's reflow costs predictability for little gain.

## Themes

The screens use the theme colors only (`ui_col`: bg, fg, dim, line, focus, warn, tx, rx, hint_bg). The gallery has
Chats and Chat in the light and high-contrast themes (Hebrew), and the layout check passed in both. The dark theme is
the default, so every other screen is dark.
