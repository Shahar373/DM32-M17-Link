// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Multi-tap Hebrew input (firmware/rf_tree/core/ui/m17h_input.c): every sentence of the Session 3 brief typed key by
// key on both layouts, with fast and slow typing, OK to close a character, final letters, the cursor, Back, the
// language key, the byte budget (80 and 160) and malformed text. The stored UTF-8 must equal the intended logical
// text byte for byte.
#include <stdio.h>
#include <string.h>

#include "m17h_input.h"
#include "m17h_text.h"

static int fails, checks;

#define CHECK(c, ...) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d: ", __FILE__, __LINE__); \
	printf(__VA_ARGS__); printf("\n"); } } while (0)

// ---- a scripted keypad: the events the screen turns key presses into ----
typedef struct {
	m17h_in_t in;
	uint32_t now;
	int presses;
} pad_t;

static void tap(pad_t *p, uint8_t k, uint32_t gap) { p->now += gap; m17h_in_key(&p->in, k, false, p->now); p->presses++; }
static void hold(pad_t *p, uint8_t k) { p->now += 600; m17h_in_key(&p->in, k, true, p->now); p->presses++; }

// Where c sits on the keypad in language lang: key and tap count (finals are typed as their base letter)
static int find_key(const m17h_in_t *in, const char *c, int n, int *taps)
{
	static const char *const bases[][2] = { { "ך", "כ" }, { "ם", "מ" }, { "ן", "נ" }, { "ף", "פ" }, { "ץ", "צ" } };
	char want[8];
	memcpy(want, c, (size_t)n);
	want[n] = 0;
	for (unsigned i = 0; in->auto_final && i < 5; i++)
		if (strcmp(want, bases[i][0]) == 0)
			strcpy(want, bases[i][1]);
	for (int k = 0; k < 10; k++) {
		const char *s = m17h_in_keyset(in, (uint8_t)k);
		int idx = 0;
		while (*s) {
			int l;
			m17h_utf8_decode(s, strlen(s), &l);
			uint32_t cp;
			int wl;
			cp = m17h_utf8_decode(s, (size_t)l, &wl);
			bool fin = l == 2 && (cp == 0x5DA || cp == 0x5DD || cp == 0x5DF || cp == 0x5E3 || cp == 0x5E5);
			if (!(in->auto_final && fin)) {
				if ((int)strlen(want) == l && memcmp(s, want, (size_t)l) == 0) {
					*taps = idx + 1;
					return k;
				}
				idx++;
			}
			s += l;
		}
	}
	return -1;
}

static int lang_of(const char *c)
{
	uint8_t b = (uint8_t)c[0];
	if (b >= 'A' && b <= 'Z')
		return M17H_LANG_EN_UP;
	if (b >= 'a' && b <= 'z')
		return M17H_LANG_EN_LO;
	if (b == 0xD7 || b == 0xE2)
		return M17H_LANG_HE;
	return -1;	// any language: space, digits (held) and the punctuation both share
}

// Type text as an operator would. fast: taps 150 ms apart and OK to split two characters of one key; slow: 1.2 s
// between characters, so the time-out closes each one
static void type(pad_t *p, const char *text, bool fast)
{
	int last_key = -1;
	for (const char *c = text; *c; ) {
		int n;
		m17h_utf8_decode(c, strlen(c), &n);
		if (*c >= '0' && *c <= '9') {
			hold(p, (uint8_t)(*c - '0'));
			last_key = -1;
			c += n;
			continue;
		}
		int lang = lang_of(c);
		if (lang >= 0)
			while (p->in.lang != lang) {
				m17h_in_lang_next(&p->in);
				p->presses++;
				last_key = -1;
			}
		int taps;
		int k = find_key(&p->in, c, n, &taps);
		if (k < 0) {
			printf("no key for '%.*s'\n", n, c);
			fails++;
			return;
		}
		if (k == last_key) {
			if (fast) {
				m17h_in_confirm(&p->in);	// OK closes the character
				p->presses++;
			} else {
				p->now += 1200;
			}
		}
		for (int t = 0; t < taps; t++)
			tap(p, (uint8_t)k, t == 0 ? (fast ? 150 : 1200) : 150);
		last_key = k;
		c += n;
	}
}

static void typed_is(const char *text, uint8_t layout, bool fast, uint8_t cap)
{
	pad_t p = { .now = 10000 };
	CHECK(m17h_in_init(&p.in, NULL, cap, layout), "init");
	type(&p, text, fast);
	m17h_in_finish(&p.in);
	CHECK(strcmp(p.in.buf, text) == 0, "layout %c %s: typed \"%s\", stored \"%s\"", 'A' + layout,
		fast ? "fast" : "slow", text, p.in.buf);
	CHECK(p.in.len == strlen(text) && p.in.cur == p.in.len, "length");
	if (layout == M17H_LAYOUT_ALPHA && fast && cap == 80)
		printf("  %-28s %3zu B %3u chars %3d presses\n", text, strlen(text), m17h_in_chars(&p.in), p.presses);
}

static const char *const sentences[] = {
	"שלום עולם", "התקבל", "בדרך", "מה המצב?", "אני מגיע בעוד 10 דקות", "בדיקת קשר 123", "התקבל מ-RADIO A",
	"סוללה 85%", "נפגש בשעה 18:30", "מלך", "שלום", "זמן", "סוף", "עץ",
	"הכול תקין", "אצור קשר בהמשך", "צ׳יפס ב-20₪", "QSO ok, 73!", "Test (abc) 1/2",
};

static void test_sentences(void)
{
	printf("sentences (layout A, fast):\n");
	for (unsigned i = 0; i < sizeof sentences / sizeof sentences[0]; i++)
		for (uint8_t l = 0; l < M17H_LAYOUT_N; l++)
			for (int f = 0; f < 2; f++) {
				typed_is(sentences[i], l, f, 80);
				typed_is(sentences[i], l, f, 160);
			}
}

// The keys themselves, by hand: layout A, Hebrew
static void test_by_hand(void)
{
	pad_t p = { .now = 1000 };
	m17h_in_init(&p.in, NULL, 80, M17H_LAYOUT_ALPHA);
	tap(&p, 8, 100); tap(&p, 8, 100); tap(&p, 8, 100);	// ש
	CHECK(strcmp(p.in.buf, "ש") == 0, "8x3 = ש, got %s", p.in.buf);
	tap(&p, 5, 100); tap(&p, 5, 100); tap(&p, 5, 100);	// ל (י כ ל; ך left out)
	tap(&p, 3, 100); tap(&p, 3, 100); tap(&p, 3, 100);	// ו
	tap(&p, 6, 100);					// מ
	CHECK(strcmp(p.in.buf, "שלומ") == 0, "open word keeps מ, got %s", p.in.buf);
	tap(&p, 0, 100);					// space: the word ends
	CHECK(strcmp(p.in.buf, "שלום ") == 0, "space makes ם, got %s", p.in.buf);
	m17h_in_backspace(&p.in);
	CHECK(strcmp(p.in.buf, "שלום") == 0, "Back keeps ם, got %s", p.in.buf);
	tap(&p, 9, 100);					// ת after ם: the word goes on
	CHECK(strcmp(p.in.buf, "שלומת") == 0, "a letter after ם takes it back, got %s", p.in.buf);

	// Same key twice: slow (time-out) and with OK
	m17h_in_clear(&p.in);
	tap(&p, 2, 100); p.now += 1000; CHECK(m17h_in_tick(&p.in, p.now), "the time-out closes the character");
	tap(&p, 2, 100);
	CHECK(strcmp(p.in.buf, "אא") == 0, "slow 2 2 = אא, got %s", p.in.buf);
	m17h_in_confirm(&p.in); tap(&p, 2, 100); m17h_in_confirm(&p.in); tap(&p, 2, 100);
	CHECK(strcmp(p.in.buf, "אאאא") == 0, "2 OK 2 = אא, got %s", p.in.buf);
	m17h_in_clear(&p.in);
	tap(&p, 2, 100); tap(&p, 2, 100);
	CHECK(strcmp(p.in.buf, "ב") == 0, "fast 2 2 = ב, got %s", p.in.buf);
	for (int i = 0; i < 4; i++)
		tap(&p, 2, 100);				// ב ג 2 א ב: the cycle wraps
	CHECK(strcmp(p.in.buf, "ב") == 0, "the cycle wraps, got %s", p.in.buf);
	CHECK(!m17h_in_tick(&p.in, p.now + 500), "no time-out yet");

	// Layout B: א is on 3, ת on 7
	m17h_in_init(&p.in, NULL, 80, M17H_LAYOUT_PHONE);
	tap(&p, 3, 100); m17h_in_confirm(&p.in);
	tap(&p, 7, 100); tap(&p, 7, 100); tap(&p, 7, 100);
	CHECK(strcmp(p.in.buf, "את") == 0, "layout B 3, 777 = את, got %s", p.in.buf);

	// Final letters typed on purpose when auto is off; nothing is changed then
	m17h_in_init(&p.in, NULL, 80, M17H_LAYOUT_ALPHA);
	p.in.auto_final = false;
	tap(&p, 6, 100); tap(&p, 6, 100);
	CHECK(strcmp(p.in.buf, "ם") == 0, "auto off: 66 = ם, got %s", p.in.buf);
	tap(&p, 0, 100); m17h_in_finish(&p.in);
	m17h_in_init(&p.in, "שלומ", 80, M17H_LAYOUT_ALPHA);
	p.in.auto_final = false;
	m17h_in_finish(&p.in);
	CHECK(strcmp(p.in.buf, "שלומ") == 0, "auto off leaves מ");
	// Prefixes and acronyms
	m17h_in_init(&p.in, "מ-", 80, M17H_LAYOUT_ALPHA);
	m17h_in_finish(&p.in);
	CHECK(strcmp(p.in.buf, "מ-") == 0, "a one-letter word keeps מ, got %s", p.in.buf);
	m17h_in_init(&p.in, "צ׳", 80, M17H_LAYOUT_ALPHA);
	m17h_in_finish(&p.in);
	CHECK(strcmp(p.in.buf, "צ׳") == 0, "צ before geresh stays, got %s", p.in.buf);
	m17h_in_init(&p.in, "ימ.", 80, M17H_LAYOUT_ALPHA);
	m17h_in_finish(&p.in);
	CHECK(strcmp(p.in.buf, "ים.") == 0, "a word end before punctuation, got %s", p.in.buf);
	m17h_in_init(&p.in, "עץ ומ", 80, M17H_LAYOUT_ALPHA);
	m17h_in_finish(&p.in);
	CHECK(strcmp(p.in.buf, "עץ ום") == 0, "finish closes the last word, got %s", p.in.buf);
}

static void test_cursor_and_back(void)
{
	pad_t p = { .now = 1000 };
	m17h_in_init(&p.in, "שלום עולם", 80, M17H_LAYOUT_ALPHA);
	CHECK(p.in.cur == p.in.len, "cursor at the end");
	for (int i = 0; i < 7; i++)
		m17h_in_move(&p.in, -1);
	CHECK(p.in.cur == strlen("של"), "7 back = after של, cur %u", p.in.cur);
	m17h_in_backspace(&p.in);
	CHECK(strcmp(p.in.buf, "שום עולם") == 0, "Back mid-text, got %s", p.in.buf);
	tap(&p, 5, 100); tap(&p, 5, 100); tap(&p, 5, 100);
	CHECK(strcmp(p.in.buf, "שלום עולם") == 0, "insert mid-text, got %s", p.in.buf);
	m17h_in_home(&p.in);
	CHECK(m17h_in_backspace(&p.in) == M17H_IN_NOTHING && m17h_in_move(&p.in, -1) == M17H_IN_NOTHING, "start");
	m17h_in_end(&p.in);
	CHECK(m17h_in_move(&p.in, 1) == M17H_IN_NOTHING, "end");
	CHECK(m17h_in_chars(&p.in) == 9, "9 characters, got %u", m17h_in_chars(&p.in));
	// The cursor leaves an open word: its last letter becomes final
	m17h_in_init(&p.in, NULL, 80, M17H_LAYOUT_ALPHA);
	tap(&p, 5, 100); tap(&p, 6, 100);			// ימ
	m17h_in_move(&p.in, -1);
	CHECK(strcmp(p.in.buf, "ים") == 0, "leaving the word closes it, got %s", p.in.buf);
	// Back on the open character deletes it whole (2 bytes)
	m17h_in_end(&p.in);
	tap(&p, 2, 100);
	m17h_in_backspace(&p.in);
	// The word is open again (the cursor is at its end), so its last letter waits until the word ends
	CHECK(strcmp(p.in.buf, "ימ") == 0 && p.in.key < 0, "Back on the open character, got %s", p.in.buf);
	m17h_in_finish(&p.in);
	CHECK(strcmp(p.in.buf, "ים") == 0, "finish, got %s", p.in.buf);
	// Clear
	m17h_in_clear(&p.in);
	CHECK(p.in.len == 0 && p.in.cur == 0 && p.in.buf[0] == 0, "clear");
}

static void test_lang_and_punct(void)
{
	pad_t p = { .now = 1000 };
	m17h_in_init(&p.in, NULL, 80, M17H_LAYOUT_ALPHA);
	CHECK(p.in.lang == M17H_LANG_HE, "starts in Hebrew");
	const char *order[] = { "ABC", "abc", "123" };
	for (int i = 0; i < 3; i++) {
		m17h_in_lang_next(&p.in);
		CHECK(strcmp(m17h_in_lang_name(p.in.lang), order[i]) == 0, "language %d", i);
	}
	tap(&p, 7, 100); tap(&p, 3, 100);	// 123: digits
	CHECK(strcmp(p.in.buf, "73") == 0, "123 types digits, got %s", p.in.buf);
	m17h_in_lang_next(&p.in);
	CHECK(p.in.lang == M17H_LANG_HE, "back to Hebrew");
	// Repeated punctuation: 1, OK, 1, OK, 1 types "..."; 1 x4 is '!'
	m17h_in_clear(&p.in);
	tap(&p, 1, 100); m17h_in_confirm(&p.in); tap(&p, 1, 100); m17h_in_confirm(&p.in); tap(&p, 1, 100);
	CHECK(strcmp(p.in.buf, "...") == 0, "..., got %s", p.in.buf);
	m17h_in_clear(&p.in);
	for (int i = 0; i < 4; i++)
		tap(&p, 1, 100);
	CHECK(strcmp(p.in.buf, "!") == 0, "1x4 = !, got %s", p.in.buf);
	// Held keys type their digit in any language
	hold(&p, 0);
	hold(&p, 9);
	CHECK(strcmp(p.in.buf, "!09") == 0, "held 0 9, got %s", p.in.buf);
}

static void test_budget(void)
{
	pad_t p = { .now = 1000 };
	// 80 bytes: 40 Hebrew letters fit, the 41st is refused and nothing is cut
	m17h_in_init(&p.in, NULL, 80, M17H_LAYOUT_ALPHA);
	for (int i = 0; i < 40; i++) {
		tap(&p, 2, 100);
		m17h_in_confirm(&p.in);
	}
	CHECK(p.in.len == 80, "40 letters = 80 B");
	CHECK(m17h_in_key(&p.in, 2, false, p.now += 100) == M17H_IN_FULL && p.in.len == 80, "41st refused");
	CHECK(m17h_in_key(&p.in, 0, true, p.now += 100) == M17H_IN_FULL, "no digit either");
	// 79 bytes used: an ASCII character fits, a Hebrew letter does not; the cycle skips to one that fits
	m17h_in_backspace(&p.in);
	m17h_in_lang_next(&p.in);	// ABC
	tap(&p, 2, 100);
	CHECK(p.in.len == 79 && strcmp(p.in.buf + 78, "A") == 0, "A fits in the last byte");
	m17h_in_backspace(&p.in);
	m17h_in_lang_next(&p.in); m17h_in_lang_next(&p.in); m17h_in_lang_next(&p.in);	// Hebrew
	CHECK(m17h_in_key(&p.in, 2, false, p.now += 100) == M17H_IN_DONE && p.in.len == 80, "78 B and a letter make 80");
	// 79 bytes, open Hebrew letter at the end: the cycle reaches '2' (1 byte) and wraps over the letters
	m17h_in_init(&p.in, NULL, 80, M17H_LAYOUT_ALPHA);
	for (int i = 0; i < 39; i++) {
		tap(&p, 2, 100);
		m17h_in_confirm(&p.in);
	}
	m17h_in_lang_next(&p.in);	// ABC
	tap(&p, 1, 100);		// '.' : 79 B
	m17h_in_lang_next(&p.in); m17h_in_lang_next(&p.in); m17h_in_lang_next(&p.in);
	CHECK(m17h_in_key(&p.in, 2, false, p.now += 100) == M17H_IN_FULL && p.in.len == 79, "a 2-byte letter in 1 byte");
	// 160 bytes: 80 letters
	m17h_in_init(&p.in, NULL, 160, M17H_LAYOUT_ALPHA);
	for (int i = 0; i < 81; i++) {
		tap(&p, 3, 100);
		m17h_in_confirm(&p.in);
	}
	CHECK(p.in.len == 160 && m17h_in_chars(&p.in) == 80, "160 B = 80 letters");
	// A budget over the maximum is clamped; a text longer than the budget is refused whole
	CHECK(m17h_in_init(&p.in, NULL, 250, 0) && p.in.cap == M17H_IN_CAP_MAX, "clamp");
	char big[100];
	memset(big, 'x', 90);
	big[90] = 0;
	CHECK(!m17h_in_init(&p.in, big, 80, 0) && p.in.len == 0, "longer text refused, not cut");
	// A quick reply is inserted whole or not at all
	m17h_in_init(&p.in, NULL, 80, 0);
	CHECK(m17h_in_insert(&p.in, "אצור קשר בהמשך") == M17H_IN_DONE && p.in.len == 26, "insert");
	memset(big, 'y', 60);
	big[60] = 0;
	CHECK(m17h_in_insert(&p.in, big) == M17H_IN_FULL && p.in.len == 26, "insert refused whole");
}

static void test_malformed(void)
{
	pad_t p = { .now = 1000 };
	// Bytes that are not UTF-8 (a stray continuation, a cut letter): Back removes them one at a time, never more
	const char bad[] = { 'a', (char)0x80, (char)0xD7, 'b', (char)0xD7, (char)0x90, (char)0xD7, 0 };
	CHECK(m17h_in_init(&p.in, bad, 80, 0), "init");
	CHECK(m17h_in_chars(&p.in) == 6, "6 characters, got %u", m17h_in_chars(&p.in));
	m17h_in_backspace(&p.in);
	CHECK(p.in.len == 6, "the cut lead byte alone");
	m17h_in_backspace(&p.in);
	CHECK(p.in.len == 4, "then the whole letter");
	m17h_in_move(&p.in, -1); m17h_in_move(&p.in, -1);
	CHECK(p.in.cur == 2, "cursor over the stray bytes, cur %u", p.in.cur);
	tap(&p, 2, 100);
	CHECK(memcmp(p.in.buf, "a\x80\xD7\x90\xD7" "b", 6) == 0, "insert between stray bytes keeps them");
	m17h_in_finish(&p.in);
	CHECK(m17h_in_key(&p.in, 10, false, 0) == M17H_IN_NOTHING, "key 10");
}

// Phase 11: word delete removes the word before the cursor and the spaces after it, keeps the rest in logical
// order, and gives the word now at the end its final letter back
static void test_delete_word(void)
{
	m17h_in_t in;
	CHECK(m17h_in_init(&in, "שלום עולם ", 80, M17H_LAYOUT_ALPHA), "init");
	CHECK(m17h_in_delete_word(&in) == M17H_IN_DONE && strcmp(in.buf, "שלום ") == 0, "word 1: \"%s\"", in.buf);
	CHECK(m17h_in_delete_word(&in) == M17H_IN_DONE && strcmp(in.buf, "") == 0 && in.cur == 0, "word 2: \"%s\"", in.buf);
	CHECK(m17h_in_delete_word(&in) == M17H_IN_NOTHING, "empty");
	CHECK(m17h_in_init(&in, "התקבל מ-4Z5XYZ בשעה 12:45", 80, M17H_LAYOUT_ALPHA), "init mixed");
	CHECK(m17h_in_delete_word(&in) == M17H_IN_DONE && strcmp(in.buf, "התקבל מ-4Z5XYZ בשעה ") == 0, "mixed: \"%s\"", in.buf);
	CHECK(m17h_in_delete_word(&in) == M17H_IN_DONE && strcmp(in.buf, "התקבל מ-4Z5XYZ ") == 0, "mixed 2: \"%s\"", in.buf);
	// In the middle: only the word before the cursor goes, the text after the cursor stays
	CHECK(m17h_in_init(&in, "אני בדרך הביתה", 80, M17H_LAYOUT_ALPHA), "init mid");
	for (int i = 0; i < 5; i++)		// back over "הביתה": the cursor after "בדרך "
		m17h_in_move(&in, -1);
	CHECK(m17h_in_delete_word(&in) == M17H_IN_DONE && strcmp(in.buf, "אני הביתה") == 0 &&
		in.cur == strlen("אני "), "middle: \"%s\" cur %u", in.buf, in.cur);
	// A word that loses its successor ends the text: its open letter becomes final (ש-ל-ו-מ typed, then a word)
	CHECK(m17h_in_init(&in, "שלום אבג", 80, M17H_LAYOUT_ALPHA), "init final");
	CHECK(m17h_in_delete_word(&in) == M17H_IN_DONE && strcmp(in.buf, "שלום ") == 0, "final kept: \"%s\"", in.buf);
}

int main(void)
{
	test_delete_word();
	test_by_hand();
	test_cursor_and_back();
	test_lang_and_punct();
	test_budget();
	test_malformed();
	test_sentences();
	printf("%d checks, %d failed\n", checks, fails);
	return fails != 0;
}
