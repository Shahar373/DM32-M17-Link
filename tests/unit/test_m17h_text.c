// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Host tests of the radio's Hebrew text layer (firmware/rf_tree/core/ui/m17h_text.c): the required Hebrew sentences
// through the display encoding and the bidi subset, malformed and truncated UTF-8, cutting, and the buffer limits.
//   test_m17h_text            run the tests
//   test_m17h_text --visual   read UTF-8 lines on stdin, write each in display order (code points, any BMP text): the
//                             differential test against host/sdk/python/m17link/bidi.py (tests/sdk/test_m17h_diff.py)
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "m17h_text.h"

static int fails;
#define CHECK(c) do { if (!(c)) { fails++; fprintf(stderr, "%s:%d: %s\n", __FILE__, __LINE__, #c); } } while (0)

// UTF-8 logical -> display encoding -> visual -> back to UTF-8 (the display encoding of these strings is UTF-8)
static void visual_utf8(const char *logical, char *out, size_t cap)
{
	char disp[256], vis[256];
	m17h_utf8_to_display(logical, disp, sizeof disp);
	m17h_visual(disp, -1, vis, sizeof vis);
	snprintf(out, cap, "%s", vis);
}

static const struct { const char *logical, *visual; int level; } VECTORS[] = {
	{"שלום עולם", "םלוע םולש", 1},
	{"התקבל", "לבקתה", 1},
	{"אני בדרך", "ךרדב ינא", 1},
	{"הגעתי לנקודה", "הדוקנל יתעגה", 1},
	{"בדיקת קשר", "רשק תקידב", 1},
	{"הכול תקין", "ןיקת לוכה", 1},
	{"מחכה לך בנקודה 12", "12 הדוקנב ךל הכחמ", 1},
	{"השעה עכשיו 18:30", "18:30 וישכע העשה", 1},
	{"Radio A התקבל בשעה 18:30", "Radio A 18:30 העשב לבקתה", 0},
	{"המרחק הוא 1500 מטר", "רטמ 1500 אוה קחרמה", 1},
	{"בדיקה ABC 123 שלום", "םולש ABC 123 הקידב", 1},
	{"DM32 מחובר למחשב", "DM32 בשחמל רבוחמ", 0},
	{"הודעה מספר 25 התקבלה", "הלבקתה 25 רפסמ העדוה", 1},
	{"מצב M17 פעיל", "ליעפ M17 בצמ", 1},
	{"סוללה 85%", "85% הללוס", 1},
	{"בדיקה (ABC) 123", "123 (ABC) הקידב", 1},
	{"מה המצב?", "?בצמה המ", 1},
	{"התקבל, תודה!", "!הדות ,לבקתה", 1},
	{"(הודעה) test", "test (העדוה)", 1},
	{"Hello world 42", "Hello world 42", 0},
	{"מחיר 25₪", "25₪ ריחמ", 1},
	{"צה\"ל", "ל\"הצ", 1},
	{"", "", 0},
};

static void test_vectors(void)
{
	for (size_t i = 0; i < sizeof VECTORS / sizeof VECTORS[0]; i++) {
		char out[256], disp[256];
		visual_utf8(VECTORS[i].logical, out, sizeof out);
		if (strcmp(out, VECTORS[i].visual) != 0) {
			fails++;
			fprintf(stderr, "visual(%s) = %s, want %s\n", VECTORS[i].logical, out, VECTORS[i].visual);
		}
		m17h_utf8_to_display(VECTORS[i].logical, disp, sizeof disp);
		CHECK(m17h_disp_level(disp) == VECTORS[i].level);
		// Hebrew stays two bytes a letter: the display text is the UTF-8 text when it holds nothing else
		CHECK(strcmp(disp, VECTORS[i].logical) == 0);
	}
}

static void test_utf8(void)
{
	int k;
	// valid
	CHECK(m17h_utf8_decode("\xD7\x90", 2, &k) == 0x05D0u && k == 2);
	CHECK(m17h_utf8_decode("\xE2\x82\xAA", 3, &k) == 0x20AAu && k == 3);
	CHECK(m17h_utf8_decode("\xF0\x9F\x93\xBB", 4, &k) == 0x1F4FBu && k == 4);
	// truncated: the lead byte alone, then the next byte as a new character
	CHECK(m17h_utf8_decode("\xD7", 1, &k) == M17H_REPLACEMENT && k == 1);
	CHECK(m17h_utf8_decode("\xD7" "A", 2, &k) == M17H_REPLACEMENT && k == 1);
	CHECK(m17h_utf8_decode("\xE2\x82", 2, &k) == M17H_REPLACEMENT && k == 1);
	// overlong, surrogate, beyond U+10FFFF, stray continuation, 0xFF
	CHECK(m17h_utf8_decode("\xC0\xAF", 2, &k) == M17H_REPLACEMENT && k == 1);
	CHECK(m17h_utf8_decode("\xE0\x80\xAF", 3, &k) == M17H_REPLACEMENT && k == 1);
	CHECK(m17h_utf8_decode("\xED\xA0\x80", 3, &k) == M17H_REPLACEMENT && k == 1);
	CHECK(m17h_utf8_decode("\xF4\x90\x80\x80", 4, &k) == M17H_REPLACEMENT && k == 1);
	CHECK(m17h_utf8_decode("\x80", 1, &k) == M17H_REPLACEMENT && k == 1);
	CHECK(m17h_utf8_decode("\xFF", 1, &k) == M17H_REPLACEMENT && k == 1);

	char d[64];
	// invalid bytes become '?', each on its own; the valid letters around them survive
	m17h_utf8_to_display("\xD7\x90\xFF\xD7\x91", d, sizeof d);
	CHECK(strcmp(d, "\xD7\x90?\xD7\x91") == 0);
	// a message truncated inside a letter (the last byte lost on air)
	m17h_utf8_to_display("\xD7\xA9\xD7\x9C\xD7", d, sizeof d);
	CHECK(strcmp(d, "\xD7\xA9\xD7\x9C?") == 0);
	// niqqud and bidi marks dropped; a control becomes a space; an emoji becomes '?'
	m17h_utf8_to_display("\xD7\xA9\xD6\xB8\xD7\x9C\xE2\x80\x8F\n\xF0\x9F\x93\xBB", d, sizeof d);
	CHECK(strcmp(d, "\xD7\xA9\xD7\x9C ?") == 0);
	// Latin-1 letters keep their one byte, as RadioFoundry draws them
	m17h_utf8_to_display("caf\xC3\xA9", d, sizeof d);
	CHECK(strcmp(d, "caf\xE9") == 0);
	// never half a letter at the buffer's end, and a cut text ends in the ellipsis glyph (0x80)
	m17h_utf8_to_display("\xD7\x90\xD7\x91", d, 4);
	CHECK(strcmp(d, "\xD7\x90\x80") == 0);
	m17h_utf8_to_display("\xD7\x90\xD7\x91", d, 3);	// the letter gives way to the ellipsis
	CHECK(strcmp(d, "\x80") == 0);
	m17h_utf8_to_display("abcdef", d, 4);
	CHECK(strcmp(d, "ab\x80") == 0);
	m17h_utf8_to_display("abc", d, 4);			// fits: no ellipsis
	CHECK(strcmp(d, "abc") == 0);
	m17h_utf8_to_display("abc", d, 1);
	CHECK(d[0] == 0);
	CHECK(m17h_utf8_to_display("", d, sizeof d) == 0 && d[0] == 0);
	// back to UTF-8 after an edit: Latin-1 as two bytes, Hebrew unchanged, the result too long gives 0
	char u[64];
	CHECK(m17h_display_to_utf8("caf\xE9 \xD7\xA9", u, sizeof u) == 8 && strcmp(u, "caf\xC3\xA9 \xD7\xA9") == 0);
	CHECK(m17h_display_to_utf8("\xD7\xA9\xD7\x9C", u, 4) == 0);
	for (size_t i = 0; i < sizeof VECTORS / sizeof VECTORS[0]; i++) {
		m17h_utf8_to_display(VECTORS[i].logical, d, sizeof d);
		m17h_display_to_utf8(d, u, sizeof u);
		CHECK(strcmp(u, VECTORS[i].logical) == 0);		// a round trip keeps every required sentence
	}
}

static void test_display(void)
{
	int k;
	// Hebrew is one character of two bytes; a Latin-1 multiplication sign not followed by a Hebrew byte stays itself
	CHECK(m17h_disp_next("\xD7\x90", &k) == 0x05D0u && k == 2);
	CHECK(m17h_disp_next("\xD7" "5", &k) == 0xD7u && k == 1);
	CHECK(m17h_disp_next("\xD7\x81", &k) == 0xD7u && k == 1);	// times + the middle-dot glyph code
	CHECK(m17h_disp_next("\xD6\xBE", &k) == 0x05BEu && k == 2);
	CHECK(!m17h_disp_has_rtl("caf\xE9 \xD7" "5"));
	CHECK(m17h_disp_has_rtl("N0CALL: \xD7\xA9"));
	// cutting never splits a letter
	CHECK(m17h_disp_cut("\xD7\x90\xD7\x91", 3) == 2);
	CHECK(m17h_disp_cut("ab\xD7\x90", 3) == 2);
	CHECK(m17h_disp_cut("ab\xD7\x90", 4) == 4);
	// a Latin line is unchanged; brackets are mirrored only at odd levels
	char v[256];
	m17h_visual("N0CALL: (test) 12", -1, v, sizeof v);
	CHECK(strcmp(v, "N0CALL: (test) 12") == 0);
	// a too-small buffer: the text is cut at a whole character, never overrun
	m17h_visual("\xD7\x90\xD7\x91\xD7\x92", -1, v, 4);
	CHECK(strlen(v) == 2);
	// a line longer than M17H_LINE_MAX characters: the first ones are reordered, the bytes are all kept
	char longl[200];
	size_t n = 0;
	for (int i = 0; i < 70; i++) {
		longl[n++] = (char)0xD7;
		longl[n++] = (char)(0x90 + i % 27);
	}
	longl[n] = 0;
	CHECK(m17h_visual(longl, -1, v, sizeof v) == n);
	CHECK((unsigned char)v[0] == 0xD7 && (unsigned char)v[1] == 0x90 + (M17H_LINE_MAX - 1) % 27);
	// empty and whitespace-only lines
	CHECK(m17h_visual("", -1, v, sizeof v) == 0 && v[0] == 0);
	CHECK(m17h_visual("   ", 1, v, sizeof v) == 3 && strcmp(v, "   ") == 0);
}

// --visual: code points in, code points out (no display encoding), for the differential test
static void put_utf8(uint32_t cp)
{
	if (cp < 0x80u) {
		putchar((int)cp);
	} else if (cp < 0x800u) {
		putchar((int)(0xC0u | (cp >> 6)));
		putchar((int)(0x80u | (cp & 0x3Fu)));
	} else {
		putchar((int)(0xE0u | (cp >> 12)));
		putchar((int)(0x80u | ((cp >> 6) & 0x3Fu)));
		putchar((int)(0x80u | (cp & 0x3Fu)));
	}
}

static int visual_filter(void)
{
	char line[1024];
	while (fgets(line, sizeof line, stdin)) {
		size_t len = strcspn(line, "\n");
		line[len] = 0;
		uint16_t cp[M17H_LINE_MAX];
		uint8_t lv[M17H_LINE_MAX], idx[M17H_LINE_MAX];
		int n = 0;
		for (size_t at = 0; at < len && n < M17H_LINE_MAX;) {
			int k;
			uint32_t c = m17h_utf8_decode(line + at, len - at, &k);
			cp[n++] = (uint16_t)(c > 0xFFFFu ? M17H_REPLACEMENT : c);
			at += (size_t)k;
		}
		m17h_levels(cp, n, m17h_para_level(cp, n), lv);
		m17h_order(lv, n, idx);
		for (int v = 0; v < n; v++)
			put_utf8((lv[idx[v]] & 1u) ? m17h_mirror(cp[idx[v]]) : cp[idx[v]]);
		putchar('\n');
	}
	return 0;
}

int main(int argc, char **argv)
{
	if (argc > 1 && strcmp(argv[1], "--visual") == 0)
		return visual_filter();
	test_vectors();
	test_utf8();
	test_display();
	if (fails) {
		fprintf(stderr, "%d failure(s)\n", fails);
		return 1;
	}
	printf("m17h_text: all tests passed\n");
	return 0;
}
