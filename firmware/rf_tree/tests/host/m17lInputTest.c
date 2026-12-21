// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// DM32-M17-Link keypad editor (Session 3, overlay 0204), end to end in the simulator: each sentence is typed on the
// DM32 keypad from Hub > 8 M17 messages > Write, as key presses 150 ms apart (fast) or with a 1.1 s pause between
// characters (slow), finished with OK and sent with Write's Send row through the messenger's own API. The test reads
// the message back from the Sent list: it must be the intended UTF-8, byte for byte, in logical order. It also checks
// a preview that is not sent, Back, the cursor keys, the language key, a full buffer and cancelling; with overlay
// 0205, editing, moving, copying and restoring quick replies, the All messages filter, notifications and link quality.
// The simulator has no radio: "sent" here is the simulated peer's packet path (sim/m17l_apps_sim.c), nothing else.
//   m17lInputTest [--layout 0|1] [--shots DIR]     DIR: a PNG of the editor before OK for each sentence
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "sim/ui_sim.h"
#include "ui/ui_app.h"
#include "ui/m17h_input.h"
#include "ui/m17h_text.h"
#include "m17l_rf_apps.h"
#include "config.h"

static const sim_geom_t *geom;
static unsigned fails, checks;
static const char *shots;
static uint8_t layout = CONFIG_M17LINK_INPUT_LAYOUT;
static uint8_t ed_lang = M17H_LANG_HE;		// the editor opens in the language it was left in
static uint32_t sent_before;			// the newest sent message before a run (the Sent list is kept)

#define CHECK(c, ...) do { checks++; if (!(c)) { fails++; printf("FAIL: "); printf(__VA_ARGS__); printf("\n"); } } while (0)

// The keys for text, appended to script: the same plan an operator follows (m17h_input.h key maps)
static bool keys_for(const char *text, bool fast, char *script, size_t cap)
{
	m17h_in_t in;
	m17h_in_init(&in, NULL, 80, layout);
	in.lang = ed_lang;
	int last = -1;
	size_t at = strlen(script);
#define ADD(...) do { at += (size_t)snprintf(script + at, cap - at, __VA_ARGS__); if (at >= cap) return false; } while (0)
	for (const char *c = text; *c; ) {
		int n;
		m17h_utf8_decode(c, strlen(c), &n);
		if (*c >= '0' && *c <= '9') {
			ADD(" long:%c", *c);
			last = -1;
			c += n;
			continue;
		}
		uint8_t b = (uint8_t)*c;
		int lang = b >= 'A' && b <= 'Z' ? M17H_LANG_EN_UP : b >= 'a' && b <= 'z' ? M17H_LANG_EN_LO :
			b >= 0xC0 ? M17H_LANG_HE : -1;
		if (lang >= 0)
			while (in.lang != lang) {
				m17h_in_lang_next(&in);
				ADD(" ctx");
				last = -1;
			}
		// Final letters are typed as their base letter: the editor writes the final form at the word's end
		char want[5];
		memcpy(want, c, (size_t)n);
		want[n] = 0;
		static const char *const fin[][2] = { { "ך", "כ" }, { "ם", "מ" }, { "ן", "נ" }, { "ף", "פ" }, { "ץ", "צ" } };
		for (unsigned i = 0; i < 5; i++)
			if (strcmp(want, fin[i][0]) == 0)
				strcpy(want, fin[i][1]);
		int key = -1, taps = 0;
		for (int k = 0; k < 10 && key < 0; k++) {
			int idx = 0;
			for (const char *s = m17h_in_keyset(&in, (uint8_t)k); *s; ) {
				int l;
				uint32_t cp = m17h_utf8_decode(s, strlen(s), &l);
				bool f = cp == 0x5DA || cp == 0x5DD || cp == 0x5DF || cp == 0x5E3 || cp == 0x5E5;
				if (!f) {
					idx++;
					if ((int)strlen(want) == l && memcmp(s, want, (size_t)l) == 0) {
						key = k;
						taps = idx;
						break;
					}
				}
				s += l;
			}
		}
		if (key < 0)
			return false;
		if (key == last)
			ADD(fast ? " ok" : " wait:1100");	// OK closes the character; or let the tap time run out
		for (int t = 0; t < taps; t++)
			ADD(" %d", key);
		last = key;
		c += n;
	}
	ed_lang = in.lang;
	return true;
}

static void status(ui_app_status_t *st) { ui_app_status(st); }

// The message sent since the run began, or NULL
static const m17l_msg_t *last_sent(void)
{
	m17l_apps_t *a = m17l_rf_apps();
	const m17l_msg_t *m = a != NULL ? m17l_msgr_sent_at(&a->msgr, 0) : NULL;
	return m != NULL && m->local != sent_before ? m : NULL;
}

static void mark(void)
{
	m17l_apps_t *a = m17l_rf_apps();
	const m17l_msg_t *m = a != NULL ? m17l_msgr_sent_at(&a->msgr, 0) : NULL;
	sent_before = m != NULL ? m->local : 0;
}

// Type text from Hub > 8 > Write, close it with OK and send it with Send (row 5). FP2 (F-07): a new message has no
// destination, so Send opens the picker; OK takes Everyone, OK on Send again sends
static void typed_and_sent(const char *text, bool fast)
{
	static char script[4096];
	char err[300];
	ui_app_status_t st;
	strcpy(script, "ok 8 ok");
	if (!keys_for(text, fast, script, sizeof script)) {
		CHECK(false, "no key plan for \"%s\"", text);
		return;
	}
	sim_reset(geom, SIM_MAP_D);
	mark();
	sim_count_reset();
	if (!sim_run(script, err, sizeof err)) {
		CHECK(false, "\"%s\": %s", text, err);
		return;
	}
	int presses = sim_presses() - 3;
	status(&st);
	CHECK(strcmp(st.screen, "m17a-input") == 0, "\"%s\": on %s, not the editor", text, st.screen);
	if (shots != NULL && fast) {
		static int n;
		char p[300];
		snprintf(p, sizeof p, "%s/input_%02d.png", shots, n++);
		sim_save_png(p, 1);
	}
	CHECK(last_sent() == NULL, "\"%s\": nothing is sent while typing", text);
	if (!sim_run("wait:1100 ok down down down down ok ok ok wait:500", err, sizeof err)) {
		CHECK(false, "send \"%s\": %s", text, err);
		return;
	}
	const m17l_msg_t *m = last_sent();
	CHECK(m != NULL && strcmp(m->text, text) == 0, "%s \"%s\": sent \"%s\"", fast ? "fast" : "slow", text,
		m != NULL ? m->text : "(nothing)");
	if (fast)
		printf("  %-26s %3zu B  %2d presses  %s\n", text, strlen(text), presses,
			m != NULL && strcmp(m->text, text) == 0 ? "ok" : "FAIL");
}

static void run_flow(const char *what, const char *script, const char *screen)
{
	char err[300];
	ui_app_status_t st;
	sim_reset(geom, SIM_MAP_D);
	mark();
	CHECK(sim_run(script, err, sizeof err), "%s: %s", what, err);
	status(&st);
	CHECK(screen == NULL || strcmp(st.screen, screen) == 0, "%s: on %s, expected %s", what, st.screen, screen);
}

static const char *const sentences[] = {
	"שלום עולם", "התקבל", "בדרך", "מה המצב?", "אני מגיע בעוד 10 דקות", "בדיקת קשר 123", "התקבל מ-RADIO A",
	"סוללה 85%", "נפגש בשעה 18:30", "מלך", "שלום", "זמן", "סוף", "עץ",
};

#if CONFIG_M17LINK_MSG_UX
// "ok 8" and the Downs to Messages > Conversations: the first row after the inbox (5 fixed rows, then the inbox as it
// will be once `arriving` more messages are in)
static const char *to_conv(unsigned arriving)
{
	static char k[200];
	m17l_apps_t *a = m17l_rf_apps();
	unsigned n = (a != NULL ? a->msgr.n_inbox : 0) + arriving;
	if (n > M17L_MSGR_INBOX)
		n = M17L_MSGR_INBOX;
	strcpy(k, "ok 8");
	for (unsigned i = 0; i < 5 + n; i++)
		strcat(k, " down");
	strcat(k, " ok expect:screen=m17a-conv");
	return k;
}

// The simulator starts its clock again with each flow (sim_reset), but the messenger keeps its messages and their
// stamps. A conversation flow first waits until the clock is where the last one ended, so "newest" and the
// two-minute receipt wait read as they would on the radio, whose clock only goes forward
static void conv_flow(const char *what, const char *script, const char *screen)
{
	static char t[1000];
	m17l_apps_t *a = m17l_rf_apps();
	uint32_t was = a != NULL ? a->ops.now_ms(a->ops.ctx) : 0;
	snprintf(t, sizeof t, "wait:%u %s", was > 1000u ? (unsigned)(was - 1000u) : 0u, script);
	run_flow(what, t, screen);
}
#endif

int main(int argc, char **argv)
{
	for (int i = 1; i < argc; i++) {
		if (strcmp(argv[i], "--layout") == 0 && i + 1 < argc)
			layout = (uint8_t)atoi(argv[++i]);
		else if (strcmp(argv[i], "--shots") == 0 && i + 1 < argc)
			shots = argv[++i];
	}
	geom = sim_geom_find("240x320");
	if (geom == NULL)
		return 2;
	if (layout != CONFIG_M17LINK_INPUT_LAYOUT) {
		printf("build with M17L_LAYOUT=%u for --layout %u\n", layout, layout);
		return 2;
	}
	printf("layout %c, typed on the DM32 keypad and sent (fast: 150 ms a press, OK between two letters of a key):\n",
		'A' + layout);
	for (unsigned i = 0; i < sizeof sentences / sizeof sentences[0]; i++) {
		typed_and_sent(sentences[i], true);
		typed_and_sent(sentences[i], false);
	}

	// A preview is not a send: OK keeps the text on Write, Back leaves, the Sent list stays empty
	run_flow("preview", "ok 8 ok 8 8 8 wait:1100 ok back", "m17a-msgs");
	CHECK(last_sent() == NULL, "a preview sent something");
	// Cancel: hold Back goes Home (RadioFoundry's rule for every screen); nothing is kept or sent
	run_flow("cancel", "ok 8 ok 2 3 4 long:back", "home");
	CHECK(last_sent() == NULL, "cancel sent something");
#if CONFIG_M17LINK_MSG_UX
	// Phase 11 draft (RAM only): the preview's and the cancelled text stay as a draft, so Write opens with it
	// instead of the editor; Discard needs two Selects; then Write opens empty in the editor again
	run_flow("draft restored", "ok 8 ok", "m17a-write");
	run_flow("discard once", "ok 8 ok down down down down down ok", "m17a-write");
	run_flow("discard twice", "ok 8 ok down down down down down ok ok", "m17a-msgs");
	run_flow("no draft", "ok 8 ok", "m17a-input");
	// The draft follows the typing: a held Back (Home, from every screen) keeps it, and sending it ends it. The
	// open word gets its final letter when the draft comes back
	{
		static char s[600] = "ok 8 ok";
		keys_for("שלום", true, s, sizeof s);
		strcat(s, " long:back");
		run_flow("draft typed", s, "home");
		run_flow("draft sent", "ok 8 ok down down down down ok ok ok wait:500", NULL);
		CHECK(last_sent() != NULL && strcmp(last_sent()->text, "שלום") == 0, "draft: \"%s\"",
			last_sent() != NULL ? last_sent()->text : "");
		run_flow("draft ended", "ok 8 ok", "m17a-input");
	}
	// Hold * deletes the word before the cursor: "שלום עולם" less its last word is "שלום " (the space stays)
	{
		static char s[600] = "ok 8 ok";
		keys_for("שלום עולם", true, s, sizeof s);
		strcat(s, " long:quick ok down down down down ok ok ok wait:500");
		run_flow("word delete", s, NULL);
		CHECK(last_sent() != NULL && strcmp(last_sent()->text, "שלום ") == 0, "word delete: \"%s\"",
			last_sent() != NULL ? last_sent()->text : "");
	}
#endif
	run_flow("back empty", "ok 8 ok back", "m17a-write");
	// Back deletes; Left and Right move the cursor the way Hebrew reads (Left goes on)
	{
		static char s[600] = "ok 8 ok";
		keys_for("שלום", true, s, sizeof s);
		strcat(s, " right right back");		// before ו: Back deletes ל
		keys_for("ל", true, s, sizeof s);
		strcat(s, " wait:1100 ok down down down down ok ok ok wait:500");
		run_flow("cursor", s, NULL);
	}
	CHECK(last_sent() != NULL && strcmp(last_sent()->text, "שלום") == 0, "cursor edit: \"%s\"",
		last_sent() != NULL ? last_sent()->text : "");
	// Hold * clears; * inserts a quick reply at the cursor (the first: התקבל)
	run_flow("clear and quick", "ok 8 ok 2 2 3 long:quick quick 1 wait:300 ok down down down down ok ok ok wait:500", NULL);
	CHECK(last_sent() != NULL && strcmp(last_sent()->text, "התקבל") == 0, "quick reply: \"%s\"",
		last_sent() != NULL ? last_sent()->text : "");
	// A full buffer: 41 letters, only 40 (80 bytes) are kept and the toast says so
	{
		static char s[1200] = "ok 8 ok";
		for (int i = 0; i < 41; i++)
			strcat(s, " 2 ok");
		// the 41st was refused ("The message is full"); its OK keeps the 40
		run_flow("full", s, "m17a-write");
#if CONFIG_M17LINK_MSG_UX
		run_flow("full", "ok 8 ok down down down down ok ok ok wait:500", NULL);	// the kept 80 bytes are the draft
#else
		run_flow("full", strcat(s, " down down down down ok ok ok wait:500"), NULL);
#endif
		CHECK(last_sent() != NULL && strlen(last_sent()->text) == 80, "full: %zu bytes sent",
			last_sent() != NULL ? strlen(last_sent()->text) : 0u);
	}
#if CONFIG_M17LINK_MSG_UX
	// Conversations (Phase 11): Messages > Conversations lists each station once, newest first; OK opens the thread,
	// Reply writes to that station. N0PEER (the simulator's peer) answers receipt requests, so the reply reads
	// "delivered"; 4X1ABC does not, so its reply reads "awaiting receipt" and, two minutes later, "delivery unknown".
	// Nothing is sent again by itself: the Sent list keeps one entry
	{
		static char s[900];
		m17l_apps_t *a = m17l_rf_apps();
		snprintf(s, sizeof s, "m17apps:msg,N0PEER,בדיקת_קשר wait:300 %s ok expect:screen=m17a-thread ok", to_conv(1));
		keys_for("התקבל", true, s, sizeof s);
		strcat(s, " wait:1100 ok down down down down ok wait:1500");
		conv_flow("conversation reply", s, NULL);
		const m17l_msg_t *m = last_sent();
		CHECK(m != NULL && strcmp(m->text, "התקבל") == 0 && m->state == M17L_MSG_DELIVERED,
			"reply to N0PEER: \"%s\" state %d", m != NULL ? m->text : "", m != NULL ? m->state : -1);
		snprintf(s, sizeof s, "%s ok expect:screen=m17a-thread expect:shows=delivered", to_conv(0));
		conv_flow("thread shows delivered", s, NULL);
		// 4X1ABC's message is now the newest: its conversation is the first row
		snprintf(s, sizeof s, "m17apps:msg,4X1ABC,אני_בדרך wait:300 %s ok expect:screen=m17a-thread ok", to_conv(1));
		keys_for("סוללה 85%", true, s, sizeof s);
		strcat(s, " wait:1100 ok down down down down ok wait:1500");
		conv_flow("reply without receipt", s, NULL);
		m = last_sent();
		uint32_t mine = m != NULL ? m->local : 0;
		CHECK(m != NULL && m->state == M17L_MSG_SENT && (m->flags & M17L_MSG_F_ACKREQ), "no receipt yet: state %d",
			m != NULL ? m->state : -1);
		snprintf(s, sizeof s, "%s ok expect:screen=m17a-thread expect:shows=awaiting", to_conv(0));
		conv_flow("awaiting receipt", s, NULL);
		snprintf(s, sizeof s, "wait:121000 %s ok expect:screen=m17a-thread expect:shows=unknown",
			to_conv(0));
		conv_flow("delivery unknown", s, NULL);
		unsigned same = 0;
		for (unsigned i = 0; a != NULL && i < a->msgr.n_sent; i++)
			same += strcmp(a->msgr.sent[i].text, "סוללה 85%") == 0;
		CHECK(same == 1, "delivery unknown resent by itself: %u copies", same);
#if CONFIG_M17LINK_HOME == 5
		// Home design E: my newest message, newer than the last one in, with what is known about it; the signal
		// is labeled "now" (never read as the heard station's)
		conv_flow("home E", "long:back expect:screen=home expect:shows=unknown expect:shows=now", NULL);
#endif
		// The read screen explains it; Delete asks first: one Select keeps the message, the second deletes it.
		// The thread: Reply, Quick reply, 4X1ABC's message, then mine (oldest first)
		snprintf(s, sizeof s, "%s ok down down down ok expect:screen=m17a-read expect:shows=next down down ok", to_conv(0));
		conv_flow("delete once", s, "m17a-read");
		CHECK(a != NULL && m17l_msgr_find(&a->msgr, mine) != NULL && a->msgr.sent[0].local == mine, "kept after one Delete");
		strcat(s, " ok");
		conv_flow("delete twice", s, "m17a-thread");
		CHECK(a != NULL && a->msgr.sent[0].local != mine, "deleted after two");
	}
#endif
#if CONFIG_M17LINK_QUICK_EDIT
	// Quick replies (overlay 0205): # on one of the radio's own replies (rows after the ten built-in ones) opens its
	// actions; Edit uses the same editor with the reply's own limit (M17L_MSGR_QUICK_LEN). The messenger's list is the
	// only store: the test reads it back
	{
		m17l_apps_t *a = m17l_rf_apps();
		static char s[400];
		const char *own = "ok 8 down ok down down down down down down down down down down";	// row 11: my first reply
		snprintf(s, sizeof s, "%s ctx ok back back back", own);
		keys_for("ב", true, s, sizeof s);
		strcat(s, " wait:1100 ok");
		run_flow("quick edit", s, "m17a-quick");
		CHECK(a != NULL && strcmp(a->msgr.quick[0], "ב") == 0, "quick edit: \"%s\"", a ? a->msgr.quick[0] : "");
		// A reply holds 24 bytes: the 13th Hebrew letter does not fit and is refused whole
		snprintf(s, sizeof s, "%s ctx ok back", own);
		for (int i = 0; i < 13; i++)
			strcat(s, " 2 ok");		// the 13th is refused; its OK, with nothing open, saves the 12
		run_flow("quick full", s, "m17a-quick");
		CHECK(a != NULL && strlen(a->msgr.quick[0]) == M17L_MSGR_QUICK_LEN, "quick full: %zu bytes",
			a ? strlen(a->msgr.quick[0]) : 0u);
		// Move the second reply up, then restore the eight built-in replies
		snprintf(s, sizeof s, "%s down ctx down ok", own);
		run_flow("quick move up", s, "m17a-quick");
		CHECK(a != NULL && strcmp(a->msgr.quick[0], "On my way") == 0, "move up: \"%s\"", a ? a->msgr.quick[0] : "");
#if CONFIG_M17LINK_MSG_UX
		// Restore replaces every reply of my own: one Select only asks, and keeps them
		snprintf(s, sizeof s, "%s ctx down down down down ok", own);
		run_flow("quick restore once", s, "m17a-quick-act");
		CHECK(a != NULL && strcmp(a->msgr.quick[0], "On my way") == 0, "restored after one Select: \"%s\"",
			a ? a->msgr.quick[0] : "");
		// The question is asked again on the next visit
		snprintf(s, sizeof s, "%s ctx down down down down ok back ctx down down down down ok", own);
		run_flow("quick restore, left", s, "m17a-quick-act");
		CHECK(a != NULL && strcmp(a->msgr.quick[0], "On my way") == 0, "restored after leaving: \"%s\"",
			a ? a->msgr.quick[0] : "");
#define QA_AGAIN " ok"
#else
#define QA_AGAIN ""
#endif
		snprintf(s, sizeof s, "%s ctx down down down down ok" QA_AGAIN, own);
		run_flow("quick restore", s, "m17a-quick");
		CHECK(a != NULL && strcmp(a->msgr.quick[0], "QSL") == 0 && strcmp(a->msgr.quick[1], "On my way") == 0,
			"restore: \"%s\", \"%s\"", a ? a->msgr.quick[0] : "", a ? a->msgr.quick[1] : "");
		// A built-in reply copied into my replies needs a free place: delete the last, copy, restore
		snprintf(s, sizeof s, "%s down down down down down down down ctx down down down ok" QA_AGAIN " up up up up up up up up up up up up up up up up up ctx ok", own);
		run_flow("quick copy", s, "m17a-quick");
		CHECK(a != NULL && strcmp(a->msgr.quick[M17L_MSGR_QUICK - 1u], "התקבל") == 0, "copy: \"%s\"",
			a ? a->msgr.quick[M17L_MSGR_QUICK - 1u] : "");
		if (a != NULL)
			m17l_msgr_quick_defaults(&a->msgr);
	}
#endif
#if CONFIG_M17LINK_INBOX_ALL
	// All messages: M17 and DMR in one list, # filters, OK opens a DMR message in RadioFoundry's own screen. One run
	// (the simulator keeps both inboxes between runs)
	{
		ui_app_status_t st;
		char err[300];
		run_flow("all", "m17apps:msg,4X1ABC,הגעתי msg:4251234,Net_check wait:2000 back back back ok 8 up ok", "m17a-all");
		status(&st);
		unsigned all = st.count;
		CHECK(sim_run("ctx", err, sizeof err), "all, M17: %s", err);
		status(&st);
		unsigned m17 = st.count;
		CHECK(sim_run("ctx", err, sizeof err), "all, DMR: %s", err);
		status(&st);
		CHECK(st.count >= 1 && m17 >= 1 && all == m17 + st.count, "all %u = M17 %u + DMR %u", all, m17, st.count);
		CHECK(sim_run("ok", err, sizeof err), "all, open DMR: %s", err);
		status(&st);
		CHECK(strcmp(st.screen, "message") == 0, "all, open DMR: on %s", st.screen);
	}
#endif
#if CONFIG_M17LINK_NOTICES
	// Notifications: a computer link and two messages from the same station; a host transfer is listed only. The
	// two messages within 10 s are one line counted twice, not two lines and two pop-ups (no duplicates)
	run_flow("notices", "m17host:host m17apps:msg,4X1ABC,א m17apps:msg,4X1ABC,ב m17host:xfer ok 8 up up up ok"
		" expect:shows=2x", "m17a-notices");
#endif
#if CONFIG_M17LINK_LINKQ
	// Link quality with nothing reported: the screens open and say so (no fixture: as the radio until Session 2's
	// metrics exist)
	run_flow("link quality", "m17apps:report,4X1ABC ok 8 up up ok ok", "m17a-linkq-station");
#endif
	printf("%u checks, %u failed\n", checks, fails);
	return fails != 0;
}
