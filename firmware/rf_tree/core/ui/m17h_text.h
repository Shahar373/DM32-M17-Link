// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Hebrew text on the radio's screen (CONFIG_M17LINK_HEBREW): a strict UTF-8 decoder, the display encoding's Hebrew
// extension, and a bounded subset of the Unicode Bidirectional Algorithm (UAX #9) that turns one display line from
// logical order (as stored, sent and received) into the left-to-right order it is drawn in.
//
// The display encoding. RadioFoundry's display text is one byte a character: ASCII, the glyph codes of font.h
// (0x80..0x88) and Latin-1 letters (0xA0..0xFF). With CONFIG_M17LINK_HEBREW it also carries the Hebrew letters as
// their two UTF-8 bytes (U+05D0..U+05EA: D7 90..D7 AA), the maqaf (U+05BE: D6 BE), geresh and gershayim (U+05F3,
// U+05F4: D7 B3, D7 B4) and the sheqel sign (U+20AA: E2 82 AA). Every other byte stays one character, so Latin text
// is unchanged. Each Hebrew character takes one cell of the monospaced font, as a Latin letter does.
//
// The bidi subset is a line-by-line port of host/sdk/python/m17link/bidi.py (the reference, differential-tested
// against a full UAX #9 implementation): paragraph level from the first strong character (P2/P3) or forced, W1..W7,
// N0 (paired brackets) N1, N2, I1, I2, L1 and L2, with L4 mirroring of ( ) [ ] { } < > and the guillemets. Not
// supported, on purpose: explicit embeddings, overrides and isolates (LRE..PDI and the marks LRM/RLM are dropped
// when a message is converted), Arabic letters, Arabic numbers and shaping, and Hebrew points (niqqud are dropped:
// the face has no combining marks). docs/architecture/HEBREW_SUPPORT.md has the details and the limits.
//
// Memory: no heap, and almost no stack (the UI task has little to spare: make stack-check). The work arrays of one
// line live in one static work area of about 0.4 KB, so m17h_levels and m17h_visual are not reentrant: call them from
// one task only (the UI task; the start-up screen before the scheduler). A line is reordered in its first
// M17H_LINE_MAX characters, more than a 240 px screen shows in any font (36 in the smallest); the rest is copied in
// logical order. Lines of at most M17H_LINE_MAX characters get the whole of BD16 (paired brackets): its stack of 63
// openings can never fill.
#ifndef M17H_TEXT_H
#define M17H_TEXT_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define M17H_LINE_MAX	48	// characters a line reorders
#define M17H_REPLACEMENT 0xFFFDu

// Bidi classes of the subset (UAX #9 Table 4; AL counts as R, AN as EN, LRE..PDI as ON)
enum {
	M17H_L, M17H_R, M17H_EN, M17H_ES, M17H_ET, M17H_CS, M17H_NSM, M17H_WS, M17H_S, M17H_B, M17H_ON
};

// The bidi class of a code point (unknown code points are ON, as a box is drawn for them)
uint8_t m17h_class(uint32_t cp);
// True for a code point the Hebrew face draws (the letters, maqaf, geresh, gershayim, sheqel sign)
bool m17h_drawn(uint32_t cp);
// True for a right-to-left code point (any Hebrew or Arabic letter, also one the face cannot draw)
bool m17h_rtl(uint32_t cp);
// The mirrored partner of a bracket-like code point at an odd level (L4), or cp itself
uint32_t m17h_mirror(uint32_t cp);

// Strict UTF-8 (RFC 3629): the code point at s and its length (1..4). An invalid, overlong, surrogate, out-of-range
// or truncated sequence gives U+FFFD and length 1, so the next byte is tried as a new character. avail: the bytes
// left in s (a NUL also ends a sequence)
uint32_t m17h_utf8_decode(const char *s, size_t avail, int *len);
// A received or stored UTF-8 text in the display encoding (above): control characters become spaces, Hebrew points
// and bidi formatting marks are dropped, a code point the display cannot draw becomes '?'. A character is never
// cut: when the text does not fit, out ends with the ellipsis glyph (M17H_ELLIPSIS) after the last whole character
// that leaves room for it. Returns the length written
#define M17H_ELLIPSIS	'\x80'	// GLYPH_ELLIPSIS of RadioFoundry's core/ui/font.h
size_t m17h_utf8_to_display(const char *utf8, char *out, size_t cap);
// The same for a line built from both: UTF-8 (a name, a message) after a word of the Hebrew catalog, whose letters may be one
// byte (CONFIG_M17LINK_HE_COMPACT, below). They become two-byte letters. Without that switch it is m17h_utf8_to_display
#if CONFIG_M17LINK_HE_COMPACT
size_t m17h_mixed_to_display(const char *text, char *out, size_t cap);
#else
#define m17h_mixed_to_display(text, out, cap)	m17h_utf8_to_display((text), (out), (cap))
#endif
// The inverse, for text the operator edited: Latin-1 bytes become their two UTF-8 bytes, Hebrew stays as it is, other
// glyph codes become '?'. Returns 0 when it does not fit (or for an empty text), as m17_text_from_display does
size_t m17h_display_to_utf8(const char *disp, char *out, size_t cap);
// One character of display text: its code point and length in bytes (1..3). Bytes that are not one of the multi-byte
// characters above are one character each, as in RadioFoundry
uint32_t m17h_disp_next(const char *s, int *len);
// CONFIG_M17LINK_HE_COMPACT: 0x89..0x9F, which no glyph and no Latin-1 letter uses, are the 23 commonest Hebrew letters in one
// byte. Only the Hebrew catalog holds them (tools/i18n.py --compact writes them); names, messages and typed text keep the two-byte
// letters, and m17h_display_to_utf8 turns either into UTF-8. The display functions read both, mixed in any order
#define M17H_COMPACT_FIRST	0x89u
#define M17H_COMPACT_LAST	0x9Fu
// True when a display text holds a right-to-left character
bool m17h_disp_has_rtl(const char *s);
// The display text's paragraph level: 1 when its first strong character is right-to-left, else 0
int m17h_disp_level(const char *s);
// Up to n bytes of a display text, cut back to a whole character (never inside a Hebrew letter)
size_t m17h_disp_cut(const char *s, size_t n);

// The paragraph level of n code points (P2/P3): 1 when the first strong one is R, 0 when L or none
int m17h_para_level(const uint16_t *cp, int n);
// Resolved levels (0..2) of n code points, n <= M17H_LINE_MAX, at paragraph level base (0 or 1)
void m17h_levels(const uint16_t *cp, int n, int base, uint8_t *lv);
// Visual order of n characters from their levels (L2): idx[k] is the logical index drawn k-th from the left
void m17h_order(const uint8_t *lv, int n, uint8_t *idx);
// One display line in drawing order (left to right), brackets mirrored at odd levels. base: 0 or 1, or -1 for the
// line's own paragraph level. out gets the same bytes in a new order (cap must hold strlen(s) + 1). Returns the length
size_t m17h_visual(const char *s, int base, char *out, size_t cap);

#endif
