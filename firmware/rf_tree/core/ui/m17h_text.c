// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Hebrew text on the radio's screen: UTF-8, the display encoding's Hebrew extension and a bounded UAX #9 subset
// (m17h_text.h). Plain C99 with no RadioFoundry header, so the same file runs in the firmware, in uiSim and in the
// host differential tests against host/sdk/python/m17link/bidi.py.
#include <string.h>
#include "m17h_text.h"

// ---------------------------------------------------------------- classes
// ASCII 0x20..0x7F, from UnicodeData.txt's bidi field (BN, 0x7F, counts as ON)
static const char ascii_cls[96 + 1] =
	"WOOEEEOOOOOSCSCC"	// space ! " # $ % & ' ( ) * + , - . /
	"NNNNNNNNNNCOOOOO"	// 0..9 : ; < = > ?
	"OLLLLLLLLLLLLLLL"	// @ A..O
	"LLLLLLLLLLLOOOOO"	// P..Z [ \ ] ^ _
	"OLLLLLLLLLLLLLLL"	// ` a..o
	"LLLLLLLLLLLOOOOO";	// p..z { | } ~ DEL
// Latin-1 0xA0..0xBF (0xC0..0xFF are letters but for x and the division sign)
static const char latin1_cls[32 + 1] =
	"COEEEEOOOOLOOOOO"	// NBSP (CS) iexcl cent pound curren yen brvbar sect uml copy ordf laquo not shy reg macr
	"EENNOLOOONLOOOOO";	// deg plusmn sup2 sup3 acute micro para middot cedil sup1 ordm raquo frac14..iquest

static uint8_t from_letter(char c)
{
	switch (c) {
	case 'L': return M17H_L;
	case 'N': return M17H_EN;
	case 'E': return M17H_ET;
	case 'S': return M17H_ES;
	case 'C': return M17H_CS;
	case 'W': return M17H_WS;
	default: return M17H_ON;
	}
}

uint8_t m17h_class(uint32_t cp)
{
	if (cp < 0x20u) {
		if (cp == 0x09u || cp == 0x0Bu || cp == 0x1Fu)
			return M17H_S;
		if (cp == 0x0Au || cp == 0x0Du || (cp >= 0x1Cu && cp <= 0x1Eu))
			return M17H_B;
		if (cp == 0x0Cu)
			return M17H_WS;
		return M17H_ON;			// BN
	}
	if (cp < 0x80u)
		return from_letter(ascii_cls[cp - 0x20u]);
	if (cp < 0xA0u)				// C1 controls; in display text the glyph codes of font.h
		return cp == 0x83u ? M17H_ET : cp == 0x85u ? M17H_B : M17H_ON;	// 0x83: the degree glyph
	if (cp < 0xC0u)
		return from_letter(latin1_cls[cp - 0xA0u]);
	if (cp <= 0xFFu)
		return cp == 0xD7u || cp == 0xF7u ? M17H_ON : M17H_L;
	if (cp >= 0x0300u && cp <= 0x036Fu)
		return M17H_NSM;		// combining diacritics
	if (cp >= 0x0591u && cp <= 0x05C7u) {
		if (cp == 0x05BEu || cp == 0x05C0u || cp == 0x05C3u || cp == 0x05C6u)
			return M17H_R;		// maqaf, paseq, sof pasuq, nun hafukha
		return M17H_NSM;		// points and cantillation
	}
	if (cp >= 0x0590u && cp <= 0x05FFu)
		return M17H_R;			// letters and the block's other code points
	if (cp >= 0x0600u && cp <= 0x08FFu) {
		if ((cp >= 0x0660u && cp <= 0x0669u) || (cp >= 0x06F0u && cp <= 0x06F9u))
			return M17H_EN;		// AN (and Extended Arabic-Indic EN): numbers
		return M17H_R;			// AL: Arabic, Syriac, Thaana, NKo ... (not drawn)
	}
	if (cp >= 0x2000u && cp <= 0x200Au)
		return M17H_WS;
	if (cp == 0x200Eu)
		return M17H_L;			// LRM
	if (cp == 0x200Fu)
		return M17H_R;			// RLM
	if (cp == 0x2028u)
		return M17H_WS;
	if (cp == 0x2029u)
		return M17H_B;
	if (cp >= 0x2030u && cp <= 0x2034u)
		return M17H_ET;			// per mille, primes
	if (cp >= 0x20A0u && cp <= 0x20CFu)
		return M17H_ET;			// currency signs, the sheqel sign among them
	if (cp >= 0x2010u && cp <= 0x2BFFu)
		return M17H_ON;			// punctuation, arrows, symbols
	if (cp == 0x3000u)
		return M17H_WS;
	if (cp >= 0xFB1Du && cp <= 0xFB4Fu)
		return M17H_R;			// Hebrew presentation forms
	if (cp >= 0xFB50u && cp <= 0xFDFFu)
		return M17H_R;			// Arabic presentation forms A
	if (cp >= 0xFE70u && cp <= 0xFEFFu)
		return cp == 0xFEFFu ? M17H_ON : M17H_R;
	if (cp >= 0xFFF0u)
		return M17H_ON;			// specials, U+FFFD among them
	return M17H_L;				// other letters (Latin Extended, Greek, Cyrillic, CJK ...)
}

bool m17h_drawn(uint32_t cp)
{
	return (cp >= 0x05D0u && cp <= 0x05EAu) || cp == 0x05BEu || cp == 0x05F3u || cp == 0x05F4u || cp == 0x20AAu;
}

bool m17h_rtl(uint32_t cp)
{
	return m17h_class(cp) == M17H_R;
}

uint32_t m17h_mirror(uint32_t cp)
{
	switch (cp) {
	case '(': return ')';
	case ')': return '(';
	case '[': return ']';
	case ']': return '[';
	case '{': return '}';
	case '}': return '{';
	case '<': return '>';
	case '>': return '<';
	case 0xABu: return 0xBBu;		// guillemets
	case 0xBBu: return 0xABu;
	default: return cp;
	}
}

// The closing partner of an opening paired bracket (BidiBrackets.txt, the ASCII ones), or 0
static uint16_t closing_of(uint16_t cp)
{
	return cp == '(' ? ')' : cp == '[' ? ']' : cp == '{' ? '}' : 0;
}

// ---------------------------------------------------------------- UTF-8
uint32_t m17h_utf8_decode(const char *s, size_t avail, int *len)
{
	const uint8_t *b = (const uint8_t *)s;
	*len = 1;
	if (avail == 0)
		return M17H_REPLACEMENT;
	if (b[0] < 0x80u)
		return b[0];
	int need;
	uint32_t cp, min;
	if ((b[0] & 0xE0u) == 0xC0u) {
		need = 1; cp = b[0] & 0x1Fu; min = 0x80u;
	} else if ((b[0] & 0xF0u) == 0xE0u) {
		need = 2; cp = b[0] & 0x0Fu; min = 0x800u;
	} else if ((b[0] & 0xF8u) == 0xF0u) {
		need = 3; cp = b[0] & 0x07u; min = 0x10000u;
	} else {
		return M17H_REPLACEMENT;	// a continuation byte, or 0xF8..0xFF
	}
	if ((size_t)need >= avail)
		return M17H_REPLACEMENT;	// truncated
	for (int k = 1; k <= need; k++) {
		if ((b[k] & 0xC0u) != 0x80u)
			return M17H_REPLACEMENT;	// truncated by another character (or the NUL)
		cp = (cp << 6) | (b[k] & 0x3Fu);
	}
	if (cp < min || cp > 0x10FFFFu || (cp >= 0xD800u && cp <= 0xDFFFu))
		return M17H_REPLACEMENT;	// overlong, beyond Unicode, or a surrogate
	*len = need + 1;
	return cp;
}

// A code point's bytes in the display encoding (0: it has none)
static int disp_bytes(uint32_t cp, char *o)
{
	if (cp >= 0x20u && cp < 0x7Fu) {
		o[0] = (char)cp;
		return 1;
	}
	if (cp >= 0xA0u && cp <= 0xFFu) {
		o[0] = (char)cp;		// Latin-1, one byte as RadioFoundry keeps it
		return 1;
	}
	if (cp == 0x20AAu) {
		o[0] = (char)0xE2; o[1] = (char)0x82; o[2] = (char)0xAA;
		return 3;
	}
	if (m17h_drawn(cp)) {
		o[0] = (char)(0xC0u | (cp >> 6));
		o[1] = (char)(0x80u | (cp & 0x3Fu));
		return 2;
	}
	return 0;
}

#if CONFIG_M17LINK_HE_COMPACT
static size_t to_display(const char *utf8, char *out, size_t cap, bool mixed);
size_t m17h_utf8_to_display(const char *utf8, char *out, size_t cap) { return to_display(utf8, out, cap, false); }
size_t m17h_mixed_to_display(const char *text, char *out, size_t cap) { return to_display(text, out, cap, true); }
static size_t to_display(const char *utf8, char *out, size_t cap, bool mixed)
#else
size_t m17h_utf8_to_display(const char *utf8, char *out, size_t cap)
#endif
{
	size_t n = 0, prev = 0, left = strlen(utf8);
	bool cut = false;
	if (cap == 0)
		return 0;
	while (left > 0) {
		int k;
		uint32_t cp = m17h_utf8_decode(utf8, left, &k);
#if CONFIG_M17LINK_HE_COMPACT
		if (mixed && (uint8_t)*utf8 >= M17H_COMPACT_FIRST && (uint8_t)*utf8 <= M17H_COMPACT_LAST)
			cp = m17h_disp_next(utf8, &k);
#endif
		utf8 += k;
		left -= (size_t)k;
		char o[3];
		int m;
		if (cp < 0x20u || cp == 0x7Fu || (cp >= 0x80u && cp < 0xA0u)) {
			o[0] = ' ';		// controls, a line break among them: the screen wraps by itself
			m = 1;
		} else if (m17h_class(cp) == M17H_NSM || (cp >= 0x200Bu && cp <= 0x200Fu) ||
			   (cp >= 0x202Au && cp <= 0x202Eu) || (cp >= 0x2066u && cp <= 0x2069u) || cp == 0xFEFFu) {
			continue;		// points, marks, zero-width and bidi formatting characters: not drawn
		} else {
			m = disp_bytes(cp, o);
			if (m == 0) {
				o[0] = '?';
				m = 1;
			}
		}
		if (n + (size_t)m + 1 > cap) {
			cut = true;		// never half a character
			break;
		}
		prev = n;
		memcpy(out + n, o, (size_t)m);
		n += (size_t)m;
	}
	if (cut && cap >= 2) {
		// A cut text ends in the ellipsis glyph, so the reader sees there is more: Hebrew takes two bytes a letter,
		// so a buffer can fill before the screen's width does and the list's own ellipsis never comes
		if (n + 2 > cap)
			n = prev;		// the last character makes room (it was at least one byte)
		out[n++] = M17H_ELLIPSIS;
	}
	out[n] = '\0';
	return n;
}

size_t m17h_display_to_utf8(const char *disp, char *out, size_t cap)
{
	size_t n = 0;
	if (cap == 0)
		return 0;
	while (*disp) {
		int k;
		uint32_t cp = m17h_disp_next(disp, &k);
		char o[3];
		int m;
		if (k > 1) {
			memcpy(o, disp, (size_t)k);	// the display bytes of a Hebrew character are its UTF-8
			m = k;
		} else if (cp >= 0x20u && cp < 0x7Fu) {
			o[0] = (char)cp;
			m = 1;
		} else if (cp >= 0xA0u) {
			o[0] = (char)(0xC0u | (cp >> 6));
			o[1] = (char)(0x80u | (cp & 0x3Fu));
			m = 2;
		} else {
			o[0] = '?';
			m = 1;
		}
		if (n + (size_t)m + 1 > cap)
			return 0;
		memcpy(out + n, o, (size_t)m);
		n += (size_t)m;
		disp += k;
	}
	out[n] = '\0';
	return n;
}

uint32_t m17h_disp_next(const char *s, int *len)
{
	const uint8_t *b = (const uint8_t *)s;
	*len = 1;
#if CONFIG_M17LINK_HE_COMPACT
	if (b[0] >= M17H_COMPACT_FIRST && b[0] <= M17H_COMPACT_LAST) {
		// The letters in Unicode order without the four that keep two bytes: gimel, final kaf, final pe, final tsadi
		uint32_t cp = 0x05D0u + (b[0] - M17H_COMPACT_FIRST);
		cp += cp >= 0x05D2u;
		cp += cp >= 0x05DAu;
		cp += cp >= 0x05E3u;
		cp += cp >= 0x05E5u;
		return cp;
	}
#endif
	if ((b[0] == 0xD7u && ((b[1] >= 0x90u && b[1] <= 0xAAu) || b[1] == 0xB3u || b[1] == 0xB4u)) ||
	    (b[0] == 0xD6u && b[1] == 0xBEu)) {
		*len = 2;
		return ((uint32_t)(b[0] & 0x1Fu) << 6) | (b[1] & 0x3Fu);
	}
	if (b[0] == 0xE2u && b[1] == 0x82u && b[2] == 0xAAu) {
		*len = 3;
		return 0x20AAu;
	}
	return b[0];
}

bool m17h_disp_has_rtl(const char *s)
{
	// Only the two-byte Hebrew characters are right-to-left in the display encoding
	for (; *s; s++) {
#if CONFIG_M17LINK_HE_COMPACT
		if ((uint8_t)s[0] >= M17H_COMPACT_FIRST && (uint8_t)s[0] <= M17H_COMPACT_LAST)
			return true;
#endif
		if (((uint8_t)s[0] == 0xD7u || (uint8_t)s[0] == 0xD6u) && s[1] != 0) {
			int k;
			if (m17h_disp_next(s, &k) > 0xFFu && k == 2)
				return true;
		}
	}
	return false;
}

int m17h_disp_level(const char *s)
{
	while (*s) {
		int k;
		uint8_t c = m17h_class(m17h_disp_next(s, &k));
		if (c == M17H_R)
			return 1;
		if (c == M17H_L)
			return 0;
		s += k;
	}
	return 0;
}

size_t m17h_disp_cut(const char *s, size_t n)
{
	size_t at = 0;
	while (s[at]) {
		int k;
		m17h_disp_next(s + at, &k);
		if (at + (size_t)k > n)
			break;
		at += (size_t)k;
	}
	return at;
}

// ---------------------------------------------------------------- the algorithm
// One line's work arrays (m17h_text.h, "Memory"): static, so the UI task's stack does not carry them
static struct {
	uint16_t cp[M17H_LINE_MAX];			// m17h_visual: the line's code points
	uint8_t off[M17H_LINE_MAX + 1];			// and where each starts in the bytes
	uint8_t lv[M17H_LINE_MAX], idx[M17H_LINE_MAX];
	uint8_t t[M17H_LINE_MAX];			// m17h_levels: the resolved types
	uint8_t st_pos[M17H_LINE_MAX], st_close[M17H_LINE_MAX];	// N0: the bracket stack (BD16)
	uint8_t pair_o[M17H_LINE_MAX / 2], pair_c[M17H_LINE_MAX / 2];	// and the pairs found
} w;
int m17h_para_level(const uint16_t *cp, int n)
{
	for (int i = 0; i < n; i++) {
		uint8_t c = m17h_class(cp[i]);
		if (c == M17H_R)
			return 1;
		if (c == M17H_L)
			return 0;
	}
	return 0;
}

// EN counts as R for the neutral rules (N0, N1); -1: not strong
static int strong(uint8_t t)
{
	return t == M17H_L ? M17H_L : (t == M17H_R || t == M17H_EN) ? M17H_R : -1;
}

void m17h_levels(const uint16_t *cp, int n, int base, uint8_t *lv)
{
	uint8_t *t = w.t;
	uint8_t e = base ? M17H_R : M17H_L;
	if (n > M17H_LINE_MAX)
		n = M17H_LINE_MAX;
	for (int i = 0; i < n; i++)
		t[i] = m17h_class(cp[i]);
	// W1: a non-spacing mark takes the type of the character before it (sos at the start)
	uint8_t prev = e;
	for (int i = 0; i < n; i++) {
		if (t[i] == M17H_NSM)
			t[i] = prev;
		prev = t[i];
	}
	// W2, W3: nothing to do without AL and AN (both folded into R and EN). W4: one separator between two numbers
	for (int i = 1; i + 1 < n; i++)
		if ((t[i] == M17H_ES || t[i] == M17H_CS) && t[i - 1] == M17H_EN && t[i + 1] == M17H_EN)
			t[i] = M17H_EN;
	// W5: terminators next to a number join it
	for (int i = 0; i < n;) {
		if (t[i] != M17H_ET) {
			i++;
			continue;
		}
		int j = i;
		while (j < n && t[j] == M17H_ET)
			j++;
		if ((i > 0 && t[i - 1] == M17H_EN) || (j < n && t[j] == M17H_EN))
			for (int k = i; k < j; k++)
				t[k] = M17H_EN;
		i = j;
	}
	// W6: the other separators and terminators are neutral
	for (int i = 0; i < n; i++)
		if (t[i] == M17H_ES || t[i] == M17H_CS || t[i] == M17H_ET)
			t[i] = M17H_ON;
	// W7: a number after Latin text (back to sos) is Latin
	uint8_t last = e;
	for (int i = 0; i < n; i++) {
		if (t[i] == M17H_L || t[i] == M17H_R)
			last = t[i];
		else if (t[i] == M17H_EN && last == M17H_L)
			t[i] = M17H_L;
	}
	// N0: paired brackets. BD16 finds the pairs with a stack of openings (63 in UAX #9, never full in a line this short); each pair, in the order of its opening bracket, takes the embedding direction when strong text of that
	// direction is inside it, else the other direction when that is inside and also before it
	{
		uint8_t *st_pos = w.st_pos, *st_close = w.st_close, *pair_o = w.pair_o, *pair_c = w.pair_c;
		int sp = 0, np = 0;
		for (int i = 0; i < n; i++) {
			if (t[i] != M17H_ON)
				continue;
			uint16_t cl = closing_of(cp[i]);
			if (cl != 0) {
				if (sp == M17H_LINE_MAX)
					break;		// cannot happen within M17H_LINE_MAX characters; BD16 stops at 63
				st_close[sp] = (uint8_t)cl;
				st_pos[sp++] = (uint8_t)i;
			} else if (cp[i] == ')' || cp[i] == ']' || cp[i] == '}') {
				for (int k = sp - 1; k >= 0; k--)
					if (st_close[k] == cp[i]) {
						pair_o[np] = st_pos[k];
						pair_c[np++] = (uint8_t)i;
						sp = k;
						break;
					}
			}
		}
		// sort by the opening bracket (insertion sort: a line has a handful)
		for (int a = 1; a < np; a++)
			for (int b = a; b > 0 && pair_o[b - 1] > pair_o[b]; b--) {
				uint8_t x = pair_o[b]; pair_o[b] = pair_o[b - 1]; pair_o[b - 1] = x;
				x = pair_c[b]; pair_c[b] = pair_c[b - 1]; pair_c[b - 1] = x;
			}
		for (int p = 0; p < np; p++) {
			int o = pair_o[p], c = pair_c[p];
			bool same = false, other = false;
			for (int k = o + 1; k < c; k++) {
				int s = strong(t[k]);
				if (s == e)
					same = true;
				else if (s >= 0)
					other = true;
			}
			uint8_t res;
			if (same) {
				res = e;
			} else if (other) {
				int before = e;
				for (int k = o - 1; k >= 0; k--)
					if (strong(t[k]) >= 0) {
						before = strong(t[k]);
						break;
					}
				res = (uint8_t)before;	// the other direction if the context is too, else the embedding's
			} else {
				continue;
			}
			t[o] = t[c] = res;
			for (int k = o + 1; k < n && m17h_class(cp[k]) == M17H_NSM; k++)
				t[k] = res;
			for (int k = c + 1; k < n && m17h_class(cp[k]) == M17H_NSM; k++)
				t[k] = res;
		}
	}
	// N1, N2: a run of neutrals between two strong types of one direction takes it, else the embedding direction
	for (int i = 0; i < n;) {
		if (strong(t[i]) >= 0) {
			i++;
			continue;
		}
		int j = i;
		while (j < n && strong(t[j]) < 0)
			j++;
		int before = i > 0 ? strong(t[i - 1]) : e;
		int after = j < n ? strong(t[j]) : e;
		uint8_t res = before == after ? (uint8_t)before : e;
		for (int k = i; k < j; k++)
			t[k] = res;
		i = j;
	}
	// I1, I2
	for (int i = 0; i < n; i++) {
		if (base == 0)
			lv[i] = t[i] == M17H_R ? 1 : t[i] == M17H_EN ? 2 : 0;
		else
			lv[i] = (t[i] == M17H_L || t[i] == M17H_EN) ? 2 : 1;
	}
	// L1: whitespace at the end of the line goes back to the paragraph level
	for (int i = n - 1; i >= 0; i--) {
		uint8_t c = m17h_class(cp[i]);
		if (c != M17H_WS && c != M17H_S && c != M17H_B)
			break;
		lv[i] = (uint8_t)base;
	}
}

void m17h_order(const uint8_t *lv, int n, uint8_t *idx)
{
	uint8_t top = 0;
	for (int i = 0; i < n; i++) {
		idx[i] = (uint8_t)i;
		if (lv[i] > top)
			top = lv[i];
	}
	// L2: from the highest level down to 1, reverse every run at that level or higher
	for (uint8_t level = top; level >= 1; level--) {
		for (int i = 0; i < n;) {
			if (lv[idx[i]] < level) {
				i++;
				continue;
			}
			int j = i;
			while (j < n && lv[idx[j]] >= level)
				j++;
			for (int a = i, b = j - 1; a < b; a++, b--) {
				uint8_t x = idx[a]; idx[a] = idx[b]; idx[b] = x;
			}
			i = j;
		}
	}
}

size_t m17h_visual(const char *s, int base, char *out, size_t cap)
{
	uint16_t *cp = w.cp;
	uint8_t *off = w.off, *lv = w.lv, *idx = w.idx;
	size_t total = strlen(s);
	if (cap == 0)
		return 0;
	if (total == 0) {
		out[0] = '\0';
		return 0;
	}
	if (total + 1 > cap || total > 255u) {
		// not this function's case (every caller passes a buffer as large as the text): drawn as it is, cut whole
		size_t k = m17h_disp_cut(s, cap - 1);
		memcpy(out, s, k);
		out[k] = '\0';
		return k;
	}
	int n = 0;
	size_t at = 0;
	while (s[at] && n < M17H_LINE_MAX) {
		int k;
		cp[n] = (uint16_t)m17h_disp_next(s + at, &k);
		off[n++] = (uint8_t)at;
		at += (size_t)k;
	}
	off[n] = (uint8_t)at;
	if (base < 0)
		base = m17h_para_level(cp, n);
	m17h_levels(cp, n, base, lv);
	m17h_order(lv, n, idx);
	size_t o = 0;
	for (int v = 0; v < n; v++) {
		int i = idx[v];
		size_t k = (size_t)(off[i + 1] - off[i]);
		if ((lv[i] & 1u) && m17h_mirror(cp[i]) != cp[i])
			out[o] = (char)m17h_mirror(cp[i]);	// every mirrored pair is one byte
		else
			memcpy(out + o, s + off[i], k);
		o += k;
	}
	memcpy(out + o, s + at, total - at);		// past M17H_LINE_MAX: logical order
	o += total - at;
	out[o] = '\0';
	return o;
}
