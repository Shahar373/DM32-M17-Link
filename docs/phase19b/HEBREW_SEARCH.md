<!-- SPDX-License-Identifier: MIT -->
# Phase 19B.2: Hebrew search (IR-19A-3)

Status: implemented in `m17l_conv_contains()` (`firmware/apps/m17l_conv.c`), used by the Chats search. Evidence:
HOST (`tests/messenger-ui/test_phase19b_search.c`, 67 checks in three builds) and SIMULATION (flows
`19b-search-final-letter`, `19b-search-final-none`, `19b-search-reads-nothing`). Stored text is never changed:
folding is for comparison only (`test_store_unchanged`).

## Folding rules

Both the text and the query go through the same code-point stream:

| Rule | Detail |
|---|---|
| Final letters | ך→כ, ם→מ, ן→נ, ף→פ, ץ→צ (the final form is the regular one minus 1 in Unicode) |
| ASCII case | A–Z = a–z. Other Latin letters (É) compare exactly |
| Niqqud and cantillation | ignored: U+0591–U+05BD, U+05BF, U+05C1–U+05C2, U+05C4–U+05C5, U+05C7 |
| Invisible marks | ignored: U+200B–U+200F (ZWSP, ZWNJ, ZWJ, LRM, RLM), U+202A–U+202E, U+2066–U+2069, U+FEFF |
| Hebrew punctuation | maqaf ־ = `-`, geresh ׳ = `'`, gershayim ״ = `"` |
| White space | tab, new line, CR and no-break space = space; a run of spaces = one space; the query is trimmed |
| Empty query | a query that is empty or only spaces matches nothing (it never lists every message) |
| Invalid UTF-8 | an invalid byte compares as itself; nothing is skipped silently |

Search is a substring match, so a word typed without its last letter still matches (`בדר` finds `בדרך`). Search turns
the editor's automatic final letters off; because of folding, typing `שלומ` (regular mem) finds `שלום`.

## Cases checked

| Area | Examples (from the test) |
|---|---|
| Final letters | `שלומ`→`שלום`, `ארוכ`→`ארוך`, `מסמכ`→`המסמך`, `שלום` in text without finals |
| Niqqud | `שָׁלוֹם` in the text or the query, `בְּרֵאשִׁ֖ית` with a cantillation mark |
| Mixed Hebrew and English | `ok קיבלתי` finds `OK קיבלתי, thanks` |
| Numbers and callsigns | `08:30`, `4x1abc` finds `4X1ABC`, `בשער 3` |
| Spaces, lines, punctuation | runs of spaces, a new line between words, `בית-ספר` for `בית־ספר`, `צה"ל` for `צה״ל` |
| Unicode edges | RLM in front, ZWJ inside a word, emoji, a cut sequence at the end of the text |

## Cost

About 640 B of code in images with V2 on (`cp_next` 218, `m17l_conv_contains` 136, `cp_fold` 110, `cp_ignored` 90, `fold_next` 82; measured in experimental, see [MEMORY_REPORT.md](MEMORY_REPORT.md)); 0 B in
Lean, Integration and Daily, where the Chats are not built. No RAM; the stack use is a few words (no buffer: the
comparison walks both strings). Time: 11.9 µs for a search over 20 messages (HOST x86; Phase 19A 2.5 µs); it runs once per query, not per redraw.

## Not done

- Latin letters beyond ASCII are not case-folded (É/é). The radio font has no such letters in its keypad layouts.
- No stemming and no prefix stripping (ו, ה, ב, ל, מ, ש). `בית` finds `הבית` because search is a substring
  match; nothing more is attempted.
