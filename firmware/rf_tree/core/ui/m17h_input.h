// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Typing Hebrew and English on a numeric keypad, the way phones with a keypad did (CONFIG_M17LINK_INPUT):
// multi-tap letters with a time-out, a held key for its digit, Hebrew final letters at word ends, a cursor and a
// byte budget that is never exceeded and never cuts a character.
//
// The text is kept in logical order as UTF-8, exactly as it is stored and sent. Nothing here reverses it: the screen
// reorders a copy for drawing (m17h_visual). Every character this engine writes is ASCII, a Hebrew letter, geresh,
// gershayim (two bytes each) or the sheqel sign (three bytes), so the buffer is at the same time RadioFoundry's display
// encoding with the Hebrew extension (m17h_text.h).
//
// Pure logic: no RTOS, no drawing, the time is passed in. One instance per editor; no static state, so it is
// reentrant. docs/architecture/HEBREW_INPUT.md has the key maps and the rules.
#ifndef M17H_INPUT_H
#define M17H_INPUT_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define M17H_IN_CAP_MAX	160u	// the largest byte budget (Session 2's proposed 160-byte profile); 80 today
#define M17H_IN_TAP_MS	1000u	// a second tap of the same key within this cycles the character

enum { M17H_LANG_HE, M17H_LANG_EN_UP, M17H_LANG_EN_LO, M17H_LANG_DIGITS, M17H_LANG_N };
enum { M17H_LAYOUT_ALPHA, M17H_LAYOUT_PHONE, M17H_LAYOUT_N };	// A: alphabetical; B: Israeli phone keypad

// What a key did
enum {
	M17H_IN_DONE,		// the text or the cursor changed
	M17H_IN_FULL,		// refused: the character does not fit in the byte budget (the text is unchanged)
	M17H_IN_NOTHING,	// nothing to do (Back at the start, a cursor at the end)
};

typedef struct {
	char buf[M17H_IN_CAP_MAX + 1];	// UTF-8, logical order, NUL-terminated
	uint8_t len;			// bytes in buf
	uint8_t cap;			// byte budget: len never exceeds it
	uint8_t cur;			// cursor: a byte offset on a character boundary, 0..len
	uint8_t lang;			// M17H_LANG_*
	uint8_t layout;			// M17H_LAYOUT_*
	bool auto_final;		// write final letters at word ends (and take them back when the word goes on)
	int8_t key;			// the key whose character is still open for another tap (-1: none)
	uint8_t idx;			// that character's place in its key's cycle
	uint8_t pend;			// that character's byte offset
	uint32_t ms;			// when that key was last pressed
} m17h_in_t;

// Start editing utf8 (may be NULL) with a byte budget of cap (at most M17H_IN_CAP_MAX). A text longer than cap is
// refused whole (false, an empty editor): never cut
bool m17h_in_init(m17h_in_t *in, const char *utf8, uint8_t cap, uint8_t layout);

// Key 0..9. held: a long press, which types the key's digit. now: milliseconds
uint8_t m17h_in_key(m17h_in_t *in, uint8_t k, bool held, uint32_t now);
// Close the open character when its tap time has passed. True when that changed something to show
bool m17h_in_tick(m17h_in_t *in, uint32_t now);
// Close the open character now (OK): the next tap of the same key starts a new one
bool m17h_in_confirm(m17h_in_t *in);
// Delete the character before the cursor
uint8_t m17h_in_backspace(m17h_in_t *in);
// Delete the word before the cursor and the spaces after it (Phase 11): back to the previous space or the start
uint8_t m17h_in_delete_word(m17h_in_t *in);
void m17h_in_clear(m17h_in_t *in);
// Move the cursor one character in logical order (+1 later in the text, -1 earlier)
uint8_t m17h_in_move(m17h_in_t *in, int dir);
void m17h_in_home(m17h_in_t *in);
void m17h_in_end(m17h_in_t *in);
// Insert a whole UTF-8 text at the cursor (a quick reply). Refused whole when it does not fit
uint8_t m17h_in_insert(m17h_in_t *in, const char *utf8);
// The next input language (Hebrew, ABC, abc, 123)
void m17h_in_lang_next(m17h_in_t *in);
// The finished text: the open character closed and every word end given its final letter. Returns the length
size_t m17h_in_finish(m17h_in_t *in);

// The characters key k cycles through now (UTF-8), for the key help line. The empty string for 0..9 in 123
const char *m17h_in_keyset(const m17h_in_t *in, uint8_t k);
// The number of characters in the text
uint16_t m17h_in_chars(const m17h_in_t *in);
// A short name of the input language: "עב", "ABC", "abc", "123"
const char *m17h_in_lang_name(uint8_t lang);

#endif
