// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Multi-tap Hebrew and English input (m17h_input.h). Tested by tests/unit/test_m17h_input.c
#include "m17h_input.h"

#include <string.h>

// ---- key maps (UTF-8; finals are skipped while auto_final is on) ----
// Layout A, alphabetical: the letters in alphabet order over 2..9, three a key, as the Latin letters are printed
static const char *const he_alpha[10] = {
	" 0", ".,?!-:()/%\xE2\x82\xAA\xD7\xB3\xD7\xB4" "1",
	"אבג2", "דהו3", "זחט4", "יכךל5", "מםנןס6", "עפףצץ7", "קרש8", "ת9",
};
// Layout B, the Israeli phone keypad (SI 1452 style): א on 3, ת on 7
static const char *const he_phone[10] = {
	" 0", ".,?!-:()/%\xE2\x82\xAA\xD7\xB3\xD7\xB4" "1",
	"דהו2", "אבג3", "מםנן4", "יכךל5", "זחט6", "רשת7", "צץק8", "סעפף9",
};
static const char *const en_up[10] = {
	" 0", ".,?!-:'\"()/@%&1", "ABC2", "DEF3", "GHI4", "JKL5", "MNO6", "PQRS7", "TUV8", "WXYZ9",
};
static const char *const en_lo[10] = {
	" 0", ".,?!-:'\"()/@%&1", "abc2", "def3", "ghi4", "jkl5", "mno6", "pqrs7", "tuv8", "wxyz9",
};

// ---- characters ----
// The length of the character at s (1..4); a byte that starts no valid sequence is one character
static uint8_t ch_len(const char *s, uint8_t avail)
{
	const uint8_t *b = (const uint8_t *)s;
	uint8_t n = b[0] < 0x80u ? 1u : (b[0] & 0xE0u) == 0xC0u ? 2u : (b[0] & 0xF0u) == 0xE0u ? 3u :
		(b[0] & 0xF8u) == 0xF0u ? 4u : 1u;
	if (n > avail)
		return 1;
	for (uint8_t i = 1; i < n; i++)
		if ((b[i] & 0xC0u) != 0x80u)
			return 1;
	return n;
}

// The code point of a 2-byte character at s, or 0
static uint16_t cp2(const char *s, uint8_t avail)
{
	const uint8_t *b = (const uint8_t *)s;
	if (avail < 2 || (b[0] & 0xE0u) != 0xC0u || (b[1] & 0xC0u) != 0x80u)
		return 0;
	return (uint16_t)(((b[0] & 0x1Fu) << 6) | (b[1] & 0x3Fu));
}

static bool is_letter(uint16_t cp) { return cp >= 0x05D0u && cp <= 0x05EAu; }
// Geresh and gershayim stay inside a word (צ׳, צה״ל): the letter before them is not a word end
static bool in_word(uint16_t cp) { return is_letter(cp) || cp == 0x05F3u || cp == 0x05F4u; }
// The five letters with a final form: the base form's code point (final = base - 1), or 0
static uint16_t final_base(uint16_t cp)
{
	switch (cp) {
	case 0x05DB: case 0x05DA: return 0x05DB;	// כ ך
	case 0x05DE: case 0x05DD: return 0x05DE;	// מ ם
	case 0x05E0: case 0x05DF: return 0x05E0;	// נ ן
	case 0x05E4: case 0x05E3: return 0x05E4;	// פ ף
	case 0x05E6: case 0x05E5: return 0x05E6;	// צ ץ
	default: return 0;
	}
}
static bool is_final(uint16_t cp) { uint16_t b = final_base(cp); return b != 0 && cp != b; }

static void put2(char *s, uint16_t cp)
{
	s[0] = (char)(0xC0u | (cp >> 6));
	s[1] = (char)(0x80u | (cp & 0x3Fu));
}

// The character before byte offset at: its offset (walks from the start, so a stray byte is one character)
static uint8_t prev_off(const m17h_in_t *in, uint8_t at)
{
	uint8_t i = 0, start = 0;
	while (i < at) {
		start = i;
		i = (uint8_t)(i + ch_len(in->buf + i, (uint8_t)(in->len - i)));
	}
	return start;
}

// Give every finalizable letter its form: final before a word end, base inside a word. A one-letter word keeps the
// base form (the prefixes מ-, כ-, ב-: "התקבל מ-RADIO"). The letter just before the cursor at the end of a word is
// still being typed and is left as it is (open), unless the whole text is being finished
static void norm_finals(m17h_in_t *in, bool finish)
{
	if (!in->auto_final)
		return;
	uint16_t prev = 0;
	for (uint8_t i = 0; i < in->len; ) {
		uint8_t n = ch_len(in->buf + i, (uint8_t)(in->len - i));
		uint16_t cp = n == 2 ? cp2(in->buf + i, 2) : 0;
		uint16_t base = final_base(cp);
		if (base != 0) {
			uint8_t j = (uint8_t)(i + n);
			uint16_t next = j < in->len && ch_len(in->buf + j, (uint8_t)(in->len - j)) == 2 ?
				cp2(in->buf + j, (uint8_t)(in->len - j)) : 0;
			bool word_goes_on = in_word(next);
			bool alone = !in_word(prev);
			bool open = !finish && j == in->cur && !word_goes_on;
			uint16_t want = cp;
			if (word_goes_on || alone)
				want = base;
			else if (!open)
				want = (uint16_t)(base - 1u);
			if (want != cp)
				put2(in->buf + i, want);
			cp = want;
		}
		prev = n == 2 ? cp2(in->buf + i, 2) : (uint16_t)(uint8_t)in->buf[i];
		i = (uint8_t)(i + n);
	}
}

static bool ins_at(m17h_in_t *in, uint8_t at, const char *s, uint8_t n)
{
	if ((unsigned)in->len + n > in->cap)
		return false;
	memmove(in->buf + at + n, in->buf + at, (size_t)(in->len - at) + 1u);
	memcpy(in->buf + at, s, n);
	in->len = (uint8_t)(in->len + n);
	return true;
}

static void del_at(m17h_in_t *in, uint8_t at, uint8_t n)
{
	memmove(in->buf + at, in->buf + at + n, (size_t)(in->len - at - n) + 1u);
	in->len = (uint8_t)(in->len - n);
}

// ---- key sets ----
static const char *raw_set(const m17h_in_t *in, uint8_t k)
{
	switch (in->lang) {
	case M17H_LANG_HE: return (in->layout == M17H_LAYOUT_PHONE ? he_phone : he_alpha)[k];
	case M17H_LANG_EN_UP: return en_up[k];
	case M17H_LANG_EN_LO: return en_lo[k];
	default: return "";
	}
}

// The idx-th character of key k's cycle (finals left out while auto_final is on): its bytes at *s, its length
// returned; 0 past the end
static uint8_t set_char(const m17h_in_t *in, uint8_t k, uint8_t idx, const char **s)
{
	const char *p = raw_set(in, k);
	uint8_t left = (uint8_t)strlen(p);
	while (*p != '\0') {
		uint8_t n = ch_len(p, left);
		bool skip = in->auto_final && n == 2 && is_final(cp2(p, n));
		if (!skip && idx-- == 0) {
			*s = p;
			return n;
		}
		p += n;
		left = (uint8_t)(left - n);
	}
	return 0;
}

static uint8_t set_size(const m17h_in_t *in, uint8_t k)
{
	uint8_t n = 0;
	const char *s;
	while (set_char(in, k, n, &s) != 0)
		n++;
	return n;
}

const char *m17h_in_keyset(const m17h_in_t *in, uint8_t k)
{
	return k < 10 ? raw_set(in, k) : "";
}

// ---- the editor ----
bool m17h_in_init(m17h_in_t *in, const char *utf8, uint8_t cap, uint8_t layout)
{
	memset(in, 0, sizeof *in);
	in->cap = cap > M17H_IN_CAP_MAX ? (uint8_t)M17H_IN_CAP_MAX : cap;
	in->layout = layout < M17H_LAYOUT_N ? layout : M17H_LAYOUT_ALPHA;
	in->auto_final = true;
	in->key = -1;
	size_t n = utf8 != NULL ? strlen(utf8) : 0;
	if (n > in->cap)
		return false;
	memcpy(in->buf, utf8 != NULL ? utf8 : "", n);
	in->buf[n] = '\0';
	in->len = (uint8_t)n;
	in->cur = in->len;	// Hebrew first (M17H_LANG_HE is 0); the screen may pick another
	return true;
}

bool m17h_in_confirm(m17h_in_t *in)
{
	if (in->key < 0)
		return false;
	in->key = -1;
	norm_finals(in, false);
	return true;
}

bool m17h_in_tick(m17h_in_t *in, uint32_t now)
{
	return in->key >= 0 && now - in->ms >= M17H_IN_TAP_MS && m17h_in_confirm(in);
}

// Insert one character at the cursor and make it the open one of key k (k < 0: closed)
static uint8_t type_char(m17h_in_t *in, const char *s, uint8_t n, int8_t k, uint32_t now)
{
	m17h_in_confirm(in);
	uint8_t at = in->cur;
	if (!ins_at(in, at, s, n))
		return M17H_IN_FULL;
	in->cur = (uint8_t)(at + n);
	in->key = k;
	in->idx = 0;
	in->pend = at;
	in->ms = now;
	norm_finals(in, false);
	return M17H_IN_DONE;
}

uint8_t m17h_in_key(m17h_in_t *in, uint8_t k, bool held, uint32_t now)
{
	if (k > 9)
		return M17H_IN_NOTHING;
	if (held || in->lang == M17H_LANG_DIGITS) {
		// A held key sends only its long press (no short press first: hal_input.h), so the digit is a new character
		char d = (char)('0' + k);
		return type_char(in, &d, 1, -1, now);
	}
	uint8_t size = set_size(in, k);
	if (size == 0)
		return M17H_IN_NOTHING;
	const char *s;
	if (in->key == (int8_t)k && now - in->ms < M17H_IN_TAP_MS) {
		// Another tap: the next character of the cycle that fits in place of the open one
		uint8_t old = ch_len(in->buf + in->pend, (uint8_t)(in->len - in->pend));
		for (uint8_t step = 1; step <= size; step++) {
			uint8_t idx = (uint8_t)((in->idx + step) % size);
			uint8_t n = set_char(in, k, idx, &s);
			if ((unsigned)in->len - old + n > in->cap)
				continue;
			del_at(in, in->pend, old);
			ins_at(in, in->pend, s, n);
			in->cur = (uint8_t)(in->pend + n);
			in->idx = idx;
			in->ms = now;
			norm_finals(in, false);
			return M17H_IN_DONE;
		}
		in->ms = now;
		return M17H_IN_FULL;
	}
	uint8_t n = set_char(in, k, 0, &s);
	return type_char(in, s, n, (int8_t)k, now);
}

uint8_t m17h_in_backspace(m17h_in_t *in)
{
	in->key = -1;
	if (in->cur == 0)
		return M17H_IN_NOTHING;
	uint8_t p = prev_off(in, in->cur);
	del_at(in, p, (uint8_t)(in->cur - p));
	in->cur = p;
	norm_finals(in, false);
	return M17H_IN_DONE;
}

uint8_t m17h_in_delete_word(m17h_in_t *in)
{
	in->key = -1;
	if (in->cur == 0)
		return M17H_IN_NOTHING;
	// Back over the spaces before the cursor, then over the word: everything up to the previous space or the start
	uint8_t p = in->cur;
	while (p > 0 && in->buf[prev_off(in, p)] == ' ')
		p = prev_off(in, p);
	while (p > 0 && in->buf[prev_off(in, p)] != ' ')
		p = prev_off(in, p);
	del_at(in, p, (uint8_t)(in->cur - p));
	in->cur = p;
	norm_finals(in, false);
	return M17H_IN_DONE;
}

void m17h_in_clear(m17h_in_t *in)
{
	in->len = in->cur = 0;
	in->buf[0] = '\0';
	in->key = -1;
}

uint8_t m17h_in_move(m17h_in_t *in, int dir)
{
	m17h_in_confirm(in);
	if (dir < 0) {
		if (in->cur == 0)
			return M17H_IN_NOTHING;
		in->cur = prev_off(in, in->cur);
	} else {
		if (in->cur >= in->len)
			return M17H_IN_NOTHING;
		in->cur = (uint8_t)(in->cur + ch_len(in->buf + in->cur, (uint8_t)(in->len - in->cur)));
	}
	norm_finals(in, false);
	return M17H_IN_DONE;
}

void m17h_in_home(m17h_in_t *in) { m17h_in_confirm(in); in->cur = 0; norm_finals(in, false); }
void m17h_in_end(m17h_in_t *in) { m17h_in_confirm(in); in->cur = in->len; norm_finals(in, false); }

uint8_t m17h_in_insert(m17h_in_t *in, const char *utf8)
{
	m17h_in_confirm(in);
	size_t n = strlen(utf8);
	if (n == 0)
		return M17H_IN_NOTHING;
	if (n > M17H_IN_CAP_MAX || !ins_at(in, in->cur, utf8, (uint8_t)n))
		return M17H_IN_FULL;
	in->cur = (uint8_t)(in->cur + n);
	norm_finals(in, false);
	return M17H_IN_DONE;
}

void m17h_in_lang_next(m17h_in_t *in)
{
	m17h_in_confirm(in);
	in->lang = (uint8_t)((in->lang + 1u) % M17H_LANG_N);
}

size_t m17h_in_finish(m17h_in_t *in)
{
	in->key = -1;
	norm_finals(in, true);
	return in->len;
}

uint16_t m17h_in_chars(const m17h_in_t *in)
{
	uint16_t c = 0;
	for (uint8_t i = 0; i < in->len; c++)
		i = (uint8_t)(i + ch_len(in->buf + i, (uint8_t)(in->len - i)));
	return c;
}

const char *m17h_in_lang_name(uint8_t lang)
{
	static const char *const names[M17H_LANG_N] = { "\xD7\xA2\xD7\x91", "ABC", "abc", "123" };	// עב
	return lang < M17H_LANG_N ? names[lang] : "";
}
