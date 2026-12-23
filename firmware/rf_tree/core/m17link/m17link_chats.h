// SPDX-License-Identifier: MIT
// Messenger V2 (Chats): the Phase 19A screens, moved here in Phase 19B (docs/phase19b/HANDOFF.md) so that the
// messaging work no longer edits the shared m17link_ui.c, together with the Phase 19B changes (destination metadata,
// search, quick-reply management, the voice concept). Phase 25.1 review: it is NOT byte-identical to the block it
// replaced; the differences are the Phase 19B changes. It is not a separate translation unit:
// m17link_ui.c includes it inside #if CONFIG_M17LINK_MSG_V2 at the place it had, so every static helper it uses is
// still in scope. Images without CONFIG_M17LINK_MSG_V2 do not see it. It is a .h only so that RadioFoundry's
// text-key scanner (tools/i18n.py, which reads *.c and *.h) finds its TR() marks. Never include it anywhere else.
#ifndef M17LINK_CHATS_H
#define M17LINK_CHATS_H
#ifndef M17LINK_V2_VOICE_CONCEPT
#define M17LINK_V2_VOICE_CONCEPT 0	// Phase 19B.6: the simulator alone sets it (messenger_sim.py); never a profile
#endif

// ======================= Chats (Phase 19A, overlay 0900) =======================
// docs/phase19a/MESSENGER_ARCHITECTURE.md. The Chats screens are another view of the messenger's store: the
// conversation list (design B of DESIGN_COMPARISON.md: two lines a conversation), one chat drawn as bubbles, the full
// information of one message, message and chat actions, a confirmation for every removal, local search and the quick
// reply manager. What they compute comes from m17l_conv (firmware/apps/m17l_conv.h); what they change is local: read
// marks, favorites, the filter and deletions. Sending stays where it was: Write's Send row, after the operator saw the
// text and its destination. The local state is in RAM until Phase 18A gives it a store (STORAGE_INTERFACE.md).
// Buffers are static, not on the stack: the UI task has little to spare (docs/phase16-1/STACK_ANALYSIS.md)
#include "../../m17link_apps/m17l_conv.h"
#include "codeplug/codeplug.h"

static m17l_conv_state_t cs;			// favorites and the list's filter (RAM, until Phase 18A)
static uint8_t ch_rows[M17L_CONV_ROWS], ch_n, ch_focus, ch_top;
static uint64_t ch_focus_peer;			// the focused conversation: kept when the list reorders
static uint64_t ch_peer;			// the open chat
static uint8_t th2_rows[M17L_CONV_ROWS], th2_n, th2_focus;	// th2_focus == th2_n: the draft (when there is one)
static uint32_t mi_local;			// the message the information page and its actions are for
static uint16_t mi_first, mi_max;
static bool ma_from_chat;			// message actions opened from a chat (else from the information page)
static uint8_t ca_mode;				// chat actions: 0 from the list (and general rows), 1 from a chat
static uint8_t cf_kind;				// what the confirmation removes (CF_*)
static uint8_t sr_rows[M17L_CONV_ROWS], sr_n;
static char sq[M17L_MSGR_QUICK_LEN + 1];	// the search text (UTF-8)
static uint16_t qp_row;				// the quick reply the preview shows (a row of the classic list)
static char v2_line[64];			// one wrapped line
static char v2_disp[M17L_MSGR_TEXT + 1];	// a message in display text
static char v2_name[CODEPLUG_NAME_LEN + 1];
enum { CF_DEL_MSG, CF_DEL_CHAT, CF_CLEAR_READ, CF_DEL_QUICK };

static m17l_msgr_t *v2_msgr(void)
{
	m17l_apps_t *a = apps();
	return a != NULL ? &a->msgr : NULL;
}

static uint32_t v2_now(void)
{
	m17l_apps_t *a = apps();
	return a != NULL ? a->ops.now_ms(a->ops.ctx) : 0;
}

static bool v2_rtl(void) { return strcmp(lang_code(lang_current()), "he") == 0; }
// x mirrored for a right-to-left screen: a box of width pw that starts x from the left starts x from the right
static int v2_x(int x, int pw) { return v2_rtl() ? gfx_width() - x - pw : x; }

static uint64_t v2_draft_peer(void) { return d_text[0] != '\0' ? d_dst : 0; }

static m17l_ds_info_t v2_ds(const m17l_msg_t *m, bool out)
{
	// TRANSMITTING needs the radio's own word: it is transmitting now
	return m17l_conv_ds(m, out, v2_now(), ui_view()->state == RS_TX, M17A_RECEIPT_WAIT_MS);
}

// Contact names of the stations on the screen. The shared cache (ui_m17_contact_name) keeps 3, and a miss is one pass
// over the contact table in flash: a list of 6 rows would make 6 passes on every redraw. 8 entries cover a screen; all
// are dropped when the codeplug changes (codeplug_serial), a miss is cached too. 200 B of RAM
#define V2_NAMES	8
static struct {
	uint64_t addr;
	char name[CODEPLUG_NAME_LEN + 1];	// empty: no contact has the address
} v2_names[V2_NAMES];
static uint8_t v2_names_n, v2_names_next;
static uint32_t v2_names_serial;

static bool v2_name_of(uint64_t addr, char out[CODEPLUG_NAME_LEN + 1])
{
	uint32_t serial = codeplug_serial();
	if (serial != v2_names_serial) {
		v2_names_serial = serial;
		v2_names_n = 0;
	}
	uint8_t i;
	for (i = 0; i < v2_names_n && v2_names[i].addr != addr; i++)
		;
	if (i == v2_names_n) {
		if (v2_names_n < V2_NAMES) {
			i = v2_names_n++;
		} else {
			i = v2_names_next;
			v2_names_next = (uint8_t)((i + 1u) % V2_NAMES);
		}
		v2_names[i].addr = addr;
		if (!ui_m17_contact_name(addr, v2_names[i].name))
			v2_names[i].name[0] = '\0';
	}
	str_copy(out, CODEPLUG_NAME_LEN + 1, v2_names[i].name);
	return out[0] != '\0';
}

// Who a conversation is with: the M17 contact's name, else the callsign; everyone for broadcast. True: a name
static bool v2_who(uint64_t peer, char *out, size_t cap)
{
	if (peer == M17L_CONV_BCAST) {
		str_copy(out, cap, TR(M17A_V2_EVERYONE, "Everyone"));
		return false;
	}
	if (peer == 0 || peer == M17L_CONV_UNKNOWN) {	// Phase 19B: no source address was received
		str_copy(out, cap, TR(M17A_B_UNKNOWN, "Unknown station"));
		return false;
	}
	if (v2_name_of(peer, v2_name)) {
		str_copy(out, cap, v2_name);
		return true;
	}
	char call[12];
	m17l_addr_text(peer, call);
	str_copy(out, cap, call);
	return false;
}

// The eight states: a word for lists, a mark, a color. Every color has its word (P5)
static const char *ds_word(uint8_t st)
{
	switch (st) {
	case M17L_DS_DRAFT: return TR(M17A_DS_DRAFT, "draft");
	case M17L_DS_QUEUED: return TR(M17A_DS_QUEUED, "queued");
	case M17L_DS_TRANSMITTING: return TR(M17A_DS_TX, "transmitting");
	case M17L_DS_SENT: return TR(M17A_DS_SENT, "sent");
	case M17L_DS_DELIVERED: return TR(M17A_DS_DELIVERED, "delivered");
	case M17L_DS_FAILED: return TR(M17A_DS_FAILED, "failed");
	case M17L_DS_UNCERTAIN: return TR(M17A_DS_UNCERTAIN, "unknown");
	case M17L_DS_CANCELLED: return TR(M17A_DS_CANCELLED, "cancelled");
	default: return TR(M17A_DS_RECEIVED, "received");
	}
}

static const char *ds_mark(uint8_t st)
{
	switch (st) {
	case M17L_DS_DRAFT: return "~";
	case M17L_DS_QUEUED: return GLYPH_ELLIPSIS;
	case M17L_DS_TRANSMITTING: return GLYPH_UP;
	case M17L_DS_SENT: return GLYPH_ARROW;
	case M17L_DS_DELIVERED: return GLYPH_REPLY;	// the receipt came back
	case M17L_DS_FAILED: return "!";
	case M17L_DS_UNCERTAIN: return "?";
	case M17L_DS_CANCELLED: return "x";
	default: return "";
	}
}

static color_t ds_color(uint8_t st)
{
	switch (st) {
	case M17L_DS_FAILED: return ui_col.warn;
	case M17L_DS_UNCERTAIN: return ui_col.warn;
	case M17L_DS_TRANSMITTING: return ui_col.tx;
	case M17L_DS_DELIVERED: return ui_col.rx;
	case M17L_DS_DRAFT: case M17L_DS_QUEUED: case M17L_DS_CANCELLED: return ui_col.dim;
	default: return ui_col.fg;
	}
}

// What the state rests on, as a sentence (MESSAGE_STATES.md). Only what the messenger recorded
static const char *ds_detail(m17l_ds_info_t d, const m17l_msg_t *m)
{
	switch (d.why) {
	case M17L_DSW_WAIT_PTT: return TR(M17A_DSD_WAIT_PTT, "Goes out with your next M17 1600 voice transmission.");
	case M17L_DSW_WAIT_CHANNEL: return TR(M17A_DSD_WAIT_CH, "The radio waits for a clear channel before it transmits.");
	case M17L_DSW_AWAIT_RECEIPT: return TR(M17A_DSD_AWAIT, "Transmitted. The station's receipt has not arrived yet.");
	case M17L_DSW_NO_RECEIPT_ASKED: return TR(M17A_DET_SENT_LOCAL, "Transmitted. No receipt was asked for, so delivery is not known.");
	case M17L_DSW_BROADCAST: return TR(M17A_DET_SENT_BCAST, "Transmitted. Messages to everyone get no receipt.");
	case M17L_DSW_LONG_SMS: return TR(M17A_READ_LONG, "Sent as M17 SMS because it is over 80 bytes, so no delivery receipt can arrive.");
	case M17L_DSW_RECEIPT_LATE: return TR(M17A_DET_UNKNOWN, "No receipt so far. It can still arrive with the station's next transmission. The radio does not send the message again by itself.");
	case M17L_DSW_NO_RESULT: return why_detail(M17L_WHY_NO_RESULT);
	case M17L_DSW_RESTART: return TR(M17A_DSD_RESTART, "The radio restarted before the result was known.");
	case M17L_DSW_RADIO: return why_detail(m->why);
#if CONFIG_M17LINK_RELIABLE
	case M17L_DSW_REJECTED: return TR(M17A_DSD_REJECTED, "The station received it but refused it. The radio does not send it again.");
	case M17L_DSW_NO_ACK: return TR(M17A_DSD_NO_ACK, "Sent up to 3 times with no receipt. It may still have arrived. The radio does not send it again by itself.");
	case M17L_DSW_EXPIRED: return TR(M17A_DSD_EXPIRED, "The channel stayed busy, so it was never sent. Send it again when the channel is free.");
#endif
	default: break;
	}
	if (d.state == M17L_DS_TRANSMITTING)
		return TR(M17A_DSD_TX, "The radio is transmitting it now.");
	if (d.state == M17L_DS_DELIVERED)
		return TR(M17A_DSD_DELIVERED, "The station's receipt arrived. A receipt does not mean it was read.");
	return "";
}

// A message's age, or "--" when it has no stamp (loaded after a restart: the saved image keeps none)
static void v2_age(sbuf_t *b, const m17l_msg_t *m)
{
	if (m == NULL || !m17l_conv_time_known(m))
		sb_str(b, "--");
	else
		age_text(b, m->at_ms);
}

// The pop back to a screen of the Chats (or Messages when it is not on the stack)
static void v2_pop_to(uint8_t scr)
{
	// the search results, the list and Messages stop it too: an action from a search goes back to the results
	while (ui_depth() > 1 && ui_frame()->scr != scr && ui_frame()->scr != SCR_M17A_MSGS &&
			ui_frame()->scr != SCR_M17A_CHATS && ui_frame()->scr != SCR_M17A_SEARCH)
		ui_pop();
}

// Write opened from an action menu: Back from Write returns to the chat or the list, not to the menu
static void v2_pop_actions(void)
{
	while (ui_depth() > 1 && (ui_frame()->scr == SCR_M17A_MACT || ui_frame()->scr == SCR_M17A_CACT ||
			ui_frame()->scr == SCR_M17A_QR || ui_frame()->scr == SCR_M17A_QPREV || ui_frame()->scr == SCR_M17A_CONFIRM))
		ui_pop();
}

// ---- the conversation list ----
static void chats_rebuild(void)
{
	m17l_msgr_t *m = v2_msgr();
	(void)m17l_conv_prune(&cs, m);
	ch_n = m17l_conv_list(m, &cs, cs.filter, v2_draft_peer(), v2_now(), ch_rows);
	// the focus stays on its conversation when a new message moves it
	for (uint8_t i = 0; i < ch_n; i++)
		if (m17l_conv_row_peer(m, ch_rows[i], v2_draft_peer()) == ch_focus_peer) {
			ch_focus = i;
			break;
		}
	if (ch_focus >= ch_n)
		ch_focus = ch_n > 0 ? (uint8_t)(ch_n - 1u) : 0;
	ch_focus_peer = ch_n > 0 ? m17l_conv_row_peer(m, ch_rows[ch_focus], v2_draft_peer()) : 0;
}

static const char *filter_word(uint8_t f)
{
	switch (f) {
	case M17L_CF_UNREAD: return TR(M17A_CF_UNREAD, "Unread");
	case M17L_CF_FAILED: return TR(M17A_CF_FAILED, "Not sent or unknown");
	case M17L_CF_FAVORITE: return TR(M17A_CF_FAV, "Favorites");
	default: return TR(M17A_CF_ALL, "All chats");
	}
}

static int chats_row_h(const font_t *f) { return 2 * f->h + 6; }

static void chats_row(int y, int rh, uint8_t row, bool focus)
{
	const ui_layout_t *L = &ui_layout;
	const font_t *f = L->small;
	m17l_msgr_t *m = v2_msgr();
	int w = gfx_width();
	uint64_t dp = v2_draft_peer(), peer = m17l_conv_row_peer(m, row, dp);
	const m17l_msg_t *last = m17l_conv_msg(m, row);
	m17l_conv_sum_t s;
	m17l_conv_summary(m, &cs, peer, dp, v2_now(), &s);
	color_t fg = focus ? ui_col.focus_fg : ui_col.fg, dim = focus ? ui_col.focus_fg : ui_col.dim;
	if (focus)
		gfx_fill(0, y, w, rh - 1, ui_col.focus);
	else
		gfx_hline(4, y + rh - 1, w - 8, ui_col.line);
	char t[24], who[CODEPLUG_NAME_LEN + 1];
	sbuf_t b;
	// line 1: the favorite mark, who, the callsign after a contact's name; the age on the other side
	int y1 = y + 2, y2 = y + 3 + f->h;
	sb_init(&b, t, sizeof t);
	if (last != NULL)
		v2_age(&b, last);
	else
		sb_str(&b, TR(M17A_DS_DRAFT, "draft"));
	int tw = gfx_text_width(f, t);
	gfx_text(f, v2_x(w - 4 - tw, tw), y1, t, s.unread ? (focus ? fg : ui_col.focus) : dim);
	int x = 4;
	if (s.fav) {
		gfx_text(f, v2_x(x, f->w), y1, "*", focus ? fg : ui_col.warn);
		x += f->w + 2;
	}
	bool named = v2_who(peer, who, sizeof who);
	int room = w - x - tw - 10;
	gfx_text_fit_end(f, who, room, v2_line, sizeof v2_line);
	int nw = gfx_text_width(f, v2_line);
	gfx_text(f, v2_x(x, nw), y1, v2_line, fg);
	if (named && room - nw > 6 * f->w) {
		char call[12];
		m17l_addr_text(peer, call);
		int cw = gfx_text_width(f, call);
		if (cw <= room - nw - f->w)
			gfx_text(f, v2_x(x + nw + f->w, cw), y1, call, dim);
	}
	// line 2: the unread count or the state of my last message on the other side, then the preview
	int right = w - 4;
	if (s.unread > 0) {
		sb_init(&b, t, sizeof t);
		sb_u32(&b, s.unread, 1);
		int pw = gfx_text_width(f, t) + 2 * (f->w >= 8 ? 4 : 3);
		gfx_pill(f, v2_x(right - pw, pw), y2, f->h, t, focus ? ui_col.focus : ui_col.focus_fg,
			focus ? ui_col.focus_fg : ui_col.focus);
		right -= pw + 4;
	} else if (last != NULL && m17l_conv_ref_out(row)) {
		m17l_ds_info_t d = v2_ds(last, true);
		sb_init(&b, t, sizeof t);
		sb_str(&b, ds_mark(d.state));
		sb_chr(&b, ' ');
		sb_str(&b, ds_word(d.state));
		int sw = gfx_text_width(f, t);
		gfx_text(f, v2_x(right - sw, sw), y2, t, focus ? fg : ds_color(d.state));
		right -= sw + 6;
	}
	x = 4;
	const char *pre = NULL;
	if (s.draft) {
		pre = TR(M17A_V2_DRAFT, "Draft: ");
		TO_DISPLAY(d_text, v2_disp, sizeof v2_disp);
	} else if (last != NULL) {
		if (m17l_conv_ref_out(row)) {
			pre = TR(M17A_CV_ME, "Me: ");
		} else if (peer == M17L_CONV_BCAST) {
			// Phase 19B: a received broadcast: who wrote it, before the text
			static char from[CODEPLUG_NAME_LEN + 3];
			sbuf_t fb;
			sb_init(&fb, from, sizeof from);
			char sender[CODEPLUG_NAME_LEN + 1];
			(void)v2_who(last->peer, sender, sizeof sender);
			sb_str(&fb, sender);
			sb_str(&fb, ": ");
			pre = from;
		}
		TO_DISPLAY((last->flags & M17L_MSG_F_STATUS) && last->text[0] == '\0' ? "(status)" : last->text, v2_disp,
			sizeof v2_disp);
	} else {
		v2_disp[0] = '\0';
	}
	if (pre != NULL) {
		int pw = gfx_text_width(f, pre);
		gfx_text(f, v2_x(x, pw), y2, pre, s.draft ? (focus ? fg : ui_col.warn) : dim);
		// Phase 25B (KI-25.1-4): a Latin prefix ("4Z5XYZ: ") keeps its trailing space at its right end, which in a
		// right-to-left row is its outer side: the inner side gets a whole cell of its own, so the sender never
		// touches the text ("Copy all4Z5XYZ:" before). A left-to-right row is unchanged
		x += pw + (v2_rtl() && !m17h_disp_has_rtl(pre) ? f->w : 3);
	}
	gfx_text_fit_end(f, v2_disp, right - x, v2_line, sizeof v2_line);
	int lw = gfx_text_width(f, v2_line);
	gfx_text(f, v2_x(x, lw), y2, v2_line, s.unread > 0 ? fg : dim);
}

static void chats_draw(void)
{
	const ui_layout_t *L = &ui_layout;
	const font_t *f = L->small;
	int w = gfx_width();
	m17l_msgr_t *m = v2_msgr();
	chats_rebuild();
	gfx_clear(ui_col.bg);
	int y = ui_draw_top(ui_view(), &ui_st, TR(M17A_V2_TITLE_CHATS, "Chats"), NULL);
	// the filter and the counts: what the list holds
	char h[48];
	sbuf_t b;
	sb_init(&b, h, sizeof h);
	sb_str(&b, filter_word(cs.filter));
	sb_str(&b, " (");
	sb_u32(&b, ch_n, 1);
	sb_chr(&b, ')');
	if (m != NULL && m->unread > 0) {
		sb_str(&b, TR(M17A_V2_UNREAD_N, ", unread "));
		sb_u32(&b, m->unread, 1);
	}
	if (gfx_text_width(f, h) > w - 4)	// a long filter name in a large font: the count goes first
	{
		gfx_text_fit_end(f, h, w - 4, v2_line, sizeof v2_line);
		str_copy(h, sizeof h, v2_line);
	}
	int hw = gfx_text_width(f, h);
	gfx_text(f, v2_x(2, hw), y, h, cs.filter != M17L_CF_ALL ? ui_col.warn : ui_col.dim);
	y += f->h + 1;
	gfx_hline(0, y, w, ui_col.line);
	y += 2;
	int rh = chats_row_h(f), fit = (L->hint_y - y) / rh;
	if (fit < 1)
		fit = 1;
	if (ch_n == 0) {
		const char *l1 = cs.filter == M17L_CF_ALL ? TR(M17A_V2_EMPTY, "No messages yet") :
			TR(M17A_V2_EMPTY_FILTER, "No chats match this filter");
		const char *l2 = cs.filter == M17L_CF_ALL ? TR(M17A_V2_EMPTY_HINT, "# opens the menu: New message") :
			TR(M17A_V2_EMPTY_FILTER_HINT, "0 shows the next filter");
		int cy = y + (L->hint_y - y) / 2 - f->h;
		gfx_text(f, (w - gfx_text_width(f, l1)) / 2, cy, l1, ui_col.fg);
		gfx_text(f, (w - gfx_text_width(f, l2)) / 2, cy + f->h + 4, l2, ui_col.dim);
	} else {
		if (ch_focus < ch_top)
			ch_top = ch_focus;
		if (ch_focus >= ch_top + fit)
			ch_top = (uint8_t)(ch_focus - fit + 1);
		if (ch_top + fit > ch_n)
			ch_top = (uint8_t)(ch_n > fit ? ch_n - fit : 0);
		for (int r = 0; r < fit && ch_top + r < ch_n; r++)
			chats_row(y + r * rh, rh, ch_rows[ch_top + r], ch_top + r == ch_focus);
		// more above or below: a mark at the edge
		if (ch_top > 0)
			gfx_fill(w - 3, y, 3, 3, ui_col.dim);
		if (ch_top + fit < ch_n)
			gfx_fill(w - 3, y + fit * rh - 4, 3, 3, ui_col.dim);
	}
	ui_draw_banner(&ui_st);
	ui_draw_bottom(&ui_st, TR(M17A_V2_HINT_CHATS, "OK open  # menu  0 show"));
}

static void chats_open_focus(void)
{
	if (ch_n == 0)
		return;
	ch_peer = m17l_conv_row_peer(v2_msgr(), ch_rows[ch_focus], v2_draft_peer());
	ui_push(SCR_M17A_CHAT, 0);
}

// Up and Down (and the knob) move a focus within n rows; true when the key was one of them
static bool v2_move(const input_event_t *ev, uint8_t *focus, uint8_t n)
{
	int dir = ev->action == ACT_NAV_UP ? -1 : ev->action == ACT_NAV_DOWN ? 1 :
		ev->action == ACT_ENC_STEP ? (ev->value > 0 ? 1 : -1) : 0;
	if (dir == 0 || (ev->gesture != GESTURE_PRESS && ev->gesture != GESTURE_REPEAT && ev->action != ACT_ENC_STEP))
		return false;
	int f = *focus + dir;
	*focus = (uint8_t)(f < 0 ? 0 : f >= n ? (n > 0 ? n - 1 : 0) : f);
	return true;
}

static bool chats_key(const input_event_t *ev)
{
	chats_rebuild();
	if (v2_move(ev, &ch_focus, ch_n)) {
		ch_focus_peer = ch_n > 0 ? m17l_conv_row_peer(v2_msgr(), ch_rows[ch_focus], v2_draft_peer()) : 0;
		ui_dirty();
		return true;
	}
	if (ev->gesture != GESTURE_PRESS)
		return false;
	switch (ev->action) {
	case ACT_SELECT:
		chats_open_focus();
		return true;
	case ACT_CONTEXT:
		ca_mode = 0;
		ui_push(SCR_M17A_CACT, 0);
		return true;
	case ACT_DIGIT_0:
		// 0 steps through the filters (the DM-32 has no Left and Right keys; * stays quick settings, as on every
		// screen). The # menu's Show row does the same
		cs.filter = (uint8_t)((cs.filter + 1u) % M17L_CF_COUNT);
		cs.gen++;
		ch_focus = 0;
		ch_top = 0;
		ch_focus_peer = 0;
		ui_toast(filter_word(cs.filter));
		ui_dirty();
		return true;
	default:
		return false;
	}
}

static void chats_enter(void)
{
	ch_top = 0;
}

const ui_scr_def_t m17a_chats_screen = {
	.name = "m17a-chats", .flags = 0, .prefix = TRN(M17A_V2_TITLE_CHATS, "Chats"),
	.key = chats_key, .draw = chats_draw, .enter = chats_enter,
};

// ---- one chat ----
static void chat_rebuild(void)
{
	th2_n = m17l_conv_thread(v2_msgr(), ch_peer, th2_rows);
	uint8_t last = (uint8_t)(th2_n + (v2_draft_peer() == ch_peer && ch_peer != 0));
	if (th2_focus >= last)
		th2_focus = last > 0 ? (uint8_t)(last - 1u) : 0;
}

static bool chat_has_draft(void) { return v2_draft_peer() == ch_peer && ch_peer != 0; }
static uint8_t chat_count(void) { return (uint8_t)(th2_n + chat_has_draft()); }

// Wrap a display text into a bubble: lines of width tw, at most max (the last one shortened when more follows). Draws
// them at x, y when draw. Returns the line count
static int chat_lines(const font_t *f, const char *t, int tw, int max, bool draw, int x, int y, color_t c)
{
	int n = 0;
#if CONFIG_M17LINK_HEBREW
	int level = m17h_disp_level(t);
#endif
	while (*t && n < max) {
		const char *next = ui_wrap_line(f, t, tw, v2_line, sizeof v2_line);
		if (n == max - 1 && *next)
			gfx_text_fit_end(f, t, tw, v2_line, sizeof v2_line);
		if (draw) {
#if CONFIG_M17LINK_HEBREW
			gfx_text_base(level);
			gfx_text(f, level ? x + tw - gfx_text_width(f, v2_line) : x, y + n * f->h, v2_line, c);
			gfx_text_base(-1);
#else
			gfx_text(f, x, y + n * f->h, v2_line, c);
#endif
		}
		t = next;
		n++;
	}
	return n > 0 ? n : 1;
}

// Row k of the chat: a message, or the draft after the last one
static const m17l_msg_t *chat_msg(uint8_t k, bool *out)
{
	*out = k < th2_n && m17l_conv_ref_out(th2_rows[k]);
	return k < th2_n ? m17l_conv_msg(v2_msgr(), th2_rows[k]) : NULL;
}

static const char *chat_text(uint8_t k)
{
	bool out;
	const m17l_msg_t *m = chat_msg(k, &out);
	const char *u = m == NULL ? d_text : (m->flags & M17L_MSG_F_STATUS) && m->text[0] == '\0' ? "(status)" : m->text;
	TO_DISPLAY(u, v2_disp, sizeof v2_disp);
	return v2_disp;
}

#define CHAT_MAX_LINES	3		// a bubble's lines; the focused one shows up to 6, the rest is on OK
static int chat_block_h(const font_t *f, int bw, uint8_t k)
{
	int n = chat_lines(f, chat_text(k), bw - 8, k == th2_focus ? 2 * CHAT_MAX_LINES : CHAT_MAX_LINES, false, 0, 0, 0);
	return (n + 1) * f->h + 8;
}

static void chat_block(const font_t *f, int y, int bw, uint8_t k)
{
	bool out, draft = k >= th2_n;
	const m17l_msg_t *m = chat_msg(k, &out);
	int w = gfx_width();
	out = out || draft;
	int x = out ? w - bw - 4 : 4;
	if (v2_rtl())
		x = w - x - bw;		// Hebrew: what came in on the right, my own on the left
	int h = chat_block_h(f, bw, k) - 4;
	bool focus = k == th2_focus;
	if (out)
		gfx_round_fill(x, y, bw, h, ui_col.hint_bg);
	gfx_rect(x, y, bw, h, focus ? ui_col.focus : ui_col.line);
	if (focus)
		gfx_rect(x + 1, y + 1, bw - 2, h - 2, ui_col.focus);
	int n = chat_lines(f, chat_text(k), bw - 8, focus ? 2 * CHAT_MAX_LINES : CHAT_MAX_LINES, true, x + 4, y + 3,
		ui_col.fg);
	// the meta line: the age, the favorite mark, my message's state
	char t[40];
	sbuf_t b;
	sb_init(&b, t, sizeof t);
	m17l_ds_info_t d = { M17L_DS_DRAFT, 0 };
	if (!draft) {
		if (!out && ch_peer == M17L_CONV_BCAST) {
			// Phase 19B: Everyone holds received broadcasts from many stations: each keeps its sender
			char who[CODEPLUG_NAME_LEN + 1];
			(void)v2_who(m->peer, who, sizeof who);
			gfx_text_fit_end(f, who, bw / 2, v2_line, sizeof v2_line);
			sb_str(&b, v2_line);
			sb_str(&b, " ");
		}
		v2_age(&b, m);
		if (m17l_conv_fav_msg(&cs, m->local))
			sb_str(&b, " *");
		d = v2_ds(m, out);
	}
	int my = y + 3 + n * f->h;
	gfx_text(f, x + 4, my, t, ui_col.dim);
	if (out) {
		sb_init(&b, t, sizeof t);
		sb_str(&b, ds_mark(d.state));
		sb_chr(&b, ' ');
		sb_str(&b, ds_word(d.state));
		gfx_text(f, x + bw - 4 - gfx_text_width(f, t), my, t, ds_color(d.state));
	}
}

static void chat_draw(void)
{
	const ui_layout_t *L = &ui_layout;
	const font_t *f = L->small;
	int w = gfx_width();
	chat_rebuild();
	gfx_clear(ui_col.bg);
	char who[CODEPLUG_NAME_LEN + 1];
	bool named = v2_who(ch_peer, who, sizeof who);
	int y = ui_draw_top(ui_view(), &ui_st, NULL, who);
	// under the title: the callsign after a contact's name, or what the Everyone chat is
	char h[48];
	sbuf_t b;
	sb_init(&b, h, sizeof h);
	if (ch_peer == M17L_CONV_BCAST) {
		sb_str(&b, TR(M17A_V2_BCAST_NOTE, "To all stations, no receipts"));
	} else {
		char call[12];
		m17l_addr_text(ch_peer, call);
		if (named) {
			sb_str(&b, call);
			sb_str(&b, ", ");
		}
		sb_u32(&b, th2_n, 1);
		sb_str(&b, TR(M17A_V2_N_MSGS, " messages"));
	}
	int hw = gfx_text_width(f, h);
	gfx_text(f, v2_x(2, hw), y, h, ui_col.dim);
	y += f->h + 2;
	int bottom = L->hint_y - 2, bw = w * 3 / 4;
	uint8_t n = chat_count();
	if (n == 0) {
		const char *l1 = TR(M17A_V2_CHAT_EMPTY, "No messages in this chat");
		gfx_text(f, (w - gfx_text_width(f, l1)) / 2, y + (bottom - y) / 2 - f->h, l1, ui_col.dim);
	} else {
		// the first block shown: as many before the focus as fit with it, so the newest sits at the bottom
		int used = chat_block_h(f, bw, th2_focus);
		uint8_t top = th2_focus;
		while (top > 0 && used + chat_block_h(f, bw, (uint8_t)(top - 1u)) <= bottom - y) {
			top--;
			used += chat_block_h(f, bw, top);
		}
		// room left below the focus: fill it with older blocks first only when the focus is the last one
		if (top > 0)
			gfx_fill(w / 2 - 1, y - 2, 3, 2, ui_col.dim);
		int yy = y;
		for (uint8_t k = top; k < n; k++) {
			int bh = chat_block_h(f, bw, k);
			if (yy + bh - 4 > bottom)
				break;
			chat_block(f, yy, bw, k);
			yy += bh;
		}
	}
	ui_draw_banner(&ui_st);
	ui_draw_bottom(&ui_st, TR(M17A_V2_HINT_CHAT, "OK info  # menu  Back"));
}

static void chat_open_info(void)
{
	bool out;
	if (th2_focus >= th2_n) {		// the draft: Write opens with it
		compose_open(ch_peer, "");
		return;
	}
	const m17l_msg_t *m = chat_msg(th2_focus, &out);
	if (m == NULL)
		return;
	mi_local = m->local;
	ui_push(SCR_M17A_MINFO, 0);
}

static bool chat_key(const input_event_t *ev)
{
	chat_rebuild();
	if (v2_move(ev, &th2_focus, chat_count())) {
		ui_dirty();
		return true;
	}
	if (ev->gesture != GESTURE_PRESS)
		return false;
	bool out;
	const m17l_msg_t *m;
	switch (ev->action) {
	case ACT_SELECT:
		chat_open_info();
		return true;
	case ACT_CONTEXT:
		m = th2_focus < th2_n ? chat_msg(th2_focus, &out) : NULL;
		if (m != NULL) {
			mi_local = m->local;
			ma_from_chat = true;
			ui_push(SCR_M17A_MACT, 0);
		} else {
			ca_mode = 1;
			ui_push(SCR_M17A_CACT, 0);
		}
		return true;
	default:
		return false;
	}
}

static void chat_enter(void)
{
	// opening a chat reads it: its received messages are marked read (here, on this radio only)
	(void)m17l_conv_mark_read(v2_msgr(), ch_peer);
	th2_n = m17l_conv_thread(v2_msgr(), ch_peer, th2_rows);
	th2_focus = (uint8_t)(chat_count() > 0 ? chat_count() - 1u : 0);	// the newest
}

const ui_scr_def_t m17a_chat_screen = {
	.name = "m17a-chat", .flags = 0, .prefix = TRN(M17A_V2_TITLE_CHAT, "Chat"),
	.key = chat_key, .draw = chat_draw, .enter = chat_enter,
};

// ---- message information ----
static const m17l_msg_t *mi_msg(bool *out)
{
	m17l_msgr_t *m = v2_msgr();
	uint8_t r = m17l_conv_ref(m, mi_local);
	*out = r != 0xFFu && m17l_conv_ref_out(r);
	return m17l_conv_msg(m, r);
}

static void mi_field(sbuf_t *b, const char *label, const char *value)
{
	sb_str(b, label);
	sb_str(b, value);
	sb_chr(b, '\n');
}

// The page: the text first (what the operator came for), then every field the store has. A field the store does not
// keep says so; nothing is filled in
static const char *mi_text(void)
{
	bool out;
	const m17l_msg_t *m = mi_msg(&out);
	sbuf_t b;
	char t[CODEPLUG_NAME_LEN + 16], call[12];
	sb_init(&b, body_text, sizeof body_text);
	if (m == NULL) {
		sb_str(&b, TR(M17A_GONE, "This message is gone"));
		return body_text;
	}
	if (m->flags & M17L_MSG_F_STATUS) {
		sb_str(&b, TR(M17A_STATUS, "Status "));
		sb_u32(&b, m->code, 1);
		sb_str(&b, ": ");
	}
	TO_DISPLAY(m->text, v2_disp, sizeof v2_disp);
	sb_str(&b, v2_disp);
	sb_str(&b, "\n\n");
	// who
	bool named = v2_who(m->peer, t, sizeof t);
	m17l_addr_text(m->peer, call);
	sb_str(&b, out ? TR(M17A_MI_TO, "To: ") : TR(M17A_MI_FROM, "From: "));
	sb_str(&b, t);
	if (named) {
		sb_str(&b, " (");
		sb_str(&b, call);
		sb_chr(&b, ')');
	}
	sb_chr(&b, '\n');
	// the other end. Phase 19B: a received message's destination class, as the radio decoded it; "not recorded" for
	// one restored from an image that did not keep it (nothing is guessed)
	sb_str(&b, out ? TR(M17A_MI_FROM, "From: ") : TR(M17A_MI_TO, "To: "));
	if (out) {
		m17l_apps_t *a = apps();
		uint64_t own = a != NULL ? a->ops.own(a->ops.ctx) : 0;
		if (own != 0) {
			m17l_addr_text(own, call);
			sb_str(&b, call);
		} else {
			sb_str(&b, TR(M17A_MI_NO_CALL, "no callsign set"));
		}
	} else {
		switch (m->dst) {
		case M17L_DST_BCAST: sb_str(&b, TR(M17A_B_TO_ALL, "everyone (broadcast)")); break;
		case M17L_DST_ME: sb_str(&b, TR(M17A_B_TO_ME, "this radio")); break;
		case M17L_DST_OTHER: sb_str(&b, TR(M17A_B_TO_OTHER, "another station")); break;
		case M17L_DST_STATION: sb_str(&b, TR(M17A_B_TO_ONE, "one station (direct)")); break;
		default: sb_str(&b, TR(M17A_MI_NOT_KEPT, "not recorded")); break;
		}
	}
	sb_chr(&b, '\n');
	mi_field(&b, TR(M17A_MI_DIR, "Direction: "), out ? TR(M17A_MI_OUT, "outgoing") : TR(M17A_MI_IN, "incoming"));
	sb_str(&b, out ? TR(M17A_MI_SENT_AT, "Sent: ") : TR(M17A_MI_RX_AT, "Received: "));
	if (m17l_conv_time_known(m)) {
		age_text(&b, m->at_ms);
		sb_str(&b, TR(M17A_AGO, " ago"));
	} else {
		sb_str(&b, TR(M17A_MI_NO_TIME, "time not recorded"));
	}
	sb_chr(&b, '\n');
	m17l_ds_info_t d = v2_ds(m, out);
	if (out) {
		sb_str(&b, TR(M17A_MI_STATE, "Status: "));
		sb_str(&b, ds_word(d.state));
		sb_chr(&b, '\n');
		const char *det = ds_detail(d, m);
		if (det[0] != '\0') {
			sb_str(&b, det);
			sb_chr(&b, '\n');
		}
#if CONFIG_M17LINK_RC21 && M17L_RELIABLE
		// RC2.1: the on-air attempts and, once the receipt came, how long it took from the first hand-over
		if (m->tries > 0) {
			sb_str(&b, TR(M17X_MI_TRIES, "Attempts on air: "));
			sb_u32(&b, m->tries, 1);
			sb_chr(&b, '\n');
		}
		uint32_t lat;
		if (m17l_txm_latency(m, &lat)) {
			sb_str(&b, TR(M17X_MI_ACK_AFTER, "Receipt after: "));
			sb_u32(&b, lat / 1000u, 1);
			sb_chr(&b, '.');
			sb_u32(&b, (lat % 1000u) / 100u, 1);
			sb_str(&b, "s\n");
		}
#endif
	}
#if M17L_HD
	if ((out && M17L_HD_TX && m->via == M17L_VIA_HD) ||
	    (!out && (m->tok & (M17L_RXM_RF | M17L_RXM_HD)) == (M17L_RXM_RF | M17L_RXM_HD)))
		mi_field(&b, TR(M17A_MI_ROUTE, "Route: "), TR(M17HS_MI_ROUTE, "HD data"));
	else
#endif
	mi_field(&b, TR(M17A_MI_ROUTE, "Route: "), m->via == M17L_VIA_VOICE || (m->flags & M17L_MSG_F_VOICE) ?
		TR(M17A_MI_VOICE, "in a voice transmission") : (m->flags & M17L_MSG_F_SMS) || (m->flags & M17L_MSG_F_LONG) ?
		TR(M17A_MI_SMS, "M17 SMS") : TR(M17A_MI_PACKET, "M17Link data packet"));
	mi_field(&b, TR(M17A_MI_TYPE, "Type: "), (m->flags & M17L_MSG_F_STATUS) ? TR(M17A_MI_T_STATUS, "status") :
		TR(M17A_MI_T_TEXT, "text"));
#if CONFIG_M17LINK_RC21
	// RC2.1 (docs/rc2-1/RECEPTION_METADATA.md): what this radio measured as THIS message arrived, kept with the
	// message (m17l_apps.h, M17L_RXM_*); never the station's latest or average level
	if (!out) {
		uint32_t rx = m->tok;
		sb_str(&b, TR(M17A_MI_RECEPTION, "Reception: "));
		if (!(rx & M17L_RXM_RF)) {
			sb_str(&b, (m->flags & M17L_MSG_F_VOICE) ? TR(M17X_MI_RX_VOICE, "in a voice transmission, not measured per message") :
				TR(M17A_MI_NOT_KEPT, "not recorded"));
		} else {
#if M17L_HD
			if (rx & M17L_RXM_HD)
				sb_str(&b, TR(M17HS_MI_RX, "HD data, both checks valid"));
			else
#endif
			sb_str(&b, (rx & M17L_RXM_SMS) ? TR(M17X_MI_RX_SMS, "M17 SMS packet, CRC valid") :
				TR(M17X_MI_RX_PKT, "M17 packet, CRC valid"));
			sb_chr(&b, '\n');
			sb_str(&b, TR(M17X_MI_SIGNAL, "Signal at reception: "));
			if (rx & M17L_RXM_RSSI) {
				sb_i32(&b, m17l_rxm_rssi(rx));
				sb_str(&b, " dBm");
			} else {
				sb_str(&b, TR(M17X_UNKNOWN, "UNKNOWN"));
			}
		}
		sb_chr(&b, '\n');
		mi_field(&b, TR(M17X_MI_QUALITY, "SNR, BER: "), TR(M17X_MI_NOT_MEASURED, "not measured for packets"));
	}
#else
	if (!out)
		mi_field(&b, TR(M17A_MI_RECEPTION, "Reception: "), TR(M17A_MI_NOT_KEPT, "not recorded"));
#endif
	mi_field(&b, TR(M17A_MI_CHANNEL, "Channel: "), TR(M17A_MI_NOT_KEPT, "not recorded"));
	sb_str(&b, TR(M17A_DET_SIZE, "Size: "));
	sb_u32(&b, (uint32_t)strlen(m->text), 1);
	sb_str(&b, TR(M17A_BODY_BYTES, " bytes"));
	{	// Phase 19B.5: the characters as well (a Hebrew letter takes two bytes)
		uint32_t nc = 0;
		for (const uint8_t *q = (const uint8_t *)m->text; *q; q++)
			nc += (*q & 0xC0u) != 0x80u;
		sb_str(&b, ", ");
		sb_u32(&b, nc, 1);
		sb_str(&b, TR(M17A_B_CHARS, " characters"));
	}
	if (m->flags & M17L_MSG_F_CUT) {
		sb_str(&b, ", ");
		sb_str(&b, TR(M17A_MI_CUT, "end missing"));
	}
	sb_chr(&b, '\n');
	sb_str(&b, TR(M17A_MI_ID, "Local ID: "));
	sb_u32(&b, m->local, 1);
	if (m17l_conv_fav_msg(&cs, m->local)) {
		sb_chr(&b, '\n');
		sb_str(&b, TR(M17A_MI_FAV, "Favorite"));
	}
	return body_text;
}

// The page drawn in the small font, scrolled by lines; labels dim. The message's own lines are drawn as written
static void mi_draw(void)
{
	const ui_layout_t *L = &ui_layout;
	const font_t *f = L->small;
	int w = gfx_width();
	const char *text = mi_text();
	gfx_clear(ui_col.bg);
	int y = ui_draw_top(ui_view(), &ui_st, TR(M17A_V2_TITLE_INFO, "Message"), NULL);
	int rows = (L->hint_y - y) / f->h;
	if (rows < 1)
		rows = 1;
	// the message itself is the text before the first blank line
	const char *fields = strstr(text, "\n\n");
	int total = 0;
	for (const char *t = text; *t; total++)
		t = ui_wrap_line(f, t, w - 6, v2_line, sizeof v2_line);
	mi_max = (uint16_t)(total > rows ? total - rows : 0);
	if (mi_first > mi_max)
		mi_first = mi_max;
	const char *t = text;
#if CONFIG_M17LINK_HEBREW
	int level = 0;
#endif
	for (int i = 0; *t; i++) {
		bool starts = t == text || t[-1] == '\n', field = fields != NULL && t > fields;
#if CONFIG_M17LINK_HEBREW
		if (starts)
			level = m17h_disp_level(t);
#endif
		const char *colon = field && starts ? strchr(t, ':') : NULL;
		const char *eol = strchr(t, '\n');
		size_t lab = colon != NULL && (eol == NULL || colon < eol) && colon - t < 24 ? (size_t)(colon - t + 1) : 0;
		t = ui_wrap_line(f, t, w - 6, v2_line, sizeof v2_line);
		int r = i - mi_first;
		if (r < 0)
			continue;
		if (r >= rows)
			break;
		int yy = y + r * f->h;
		if (lab > 0 && lab < strlen(v2_line)) {
			char label[25];
			memcpy(label, v2_line, lab);
			label[lab] = '\0';
			int lw = gfx_text_width(f, label);
			const char *val = v2_line + lab;
			while (*val == ' ')
				val++;
			if (v2_rtl()) {
				gfx_text(f, w - 3 - lw, yy, label, ui_col.dim);
				gfx_text_base(1);
				gfx_text(f, w - 3 - lw - f->w - gfx_text_width(f, val), yy, val, ui_col.fg);
				gfx_text_base(-1);
			} else {
				gfx_text(f, 3, yy, label, ui_col.dim);
				gfx_text(f, 3 + lw + f->w, yy, val, ui_col.fg);
			}
		} else {
#if CONFIG_M17LINK_HEBREW
			gfx_text_base(level);
			gfx_text(f, level ? w - 3 - gfx_text_width(f, v2_line) : 3, yy, v2_line, field ? ui_col.dim : ui_col.fg);
			gfx_text_base(-1);
#else
			gfx_text(f, 3, yy, v2_line, field ? ui_col.dim : ui_col.fg);
#endif
		}
	}
	if (mi_first > 0)
		gfx_fill(w - 3, y, 3, 3, ui_col.dim);
	if (mi_first < mi_max)
		gfx_fill(w - 3, y + rows * f->h - 3, 3, 3, ui_col.dim);
	ui_draw_banner(&ui_st);
	ui_draw_bottom(&ui_st, mi_max > 0 ? TR(M17A_V2_HINT_INFO_MORE, "Up/Dn more  OK actions") :
		TR(M17A_V2_HINT_INFO, "OK actions  Back"));
}

static bool mi_key(const input_event_t *ev)
{
	int dir = ev->action == ACT_NAV_UP ? -1 : ev->action == ACT_NAV_DOWN ? 1 :
		ev->action == ACT_ENC_STEP ? (ev->value > 0 ? 1 : -1) : 0;
	if (dir != 0 && (ev->gesture == GESTURE_PRESS || ev->gesture == GESTURE_REPEAT || ev->action == ACT_ENC_STEP)) {
		int f = mi_first + dir;
		mi_first = (uint16_t)(f < 0 ? 0 : f > mi_max ? mi_max : f);
		ui_dirty();
		return true;
	}
	if (ev->gesture == GESTURE_PRESS && (ev->action == ACT_SELECT || ev->action == ACT_CONTEXT)) {
		bool out;
		if (mi_msg(&out) != NULL) {
			ma_from_chat = false;
			ui_push(SCR_M17A_MACT, 0);
		}
		return true;
	}
	return false;
}

static void mi_enter(void)
{
	bool out;
	const m17l_msg_t *m = mi_msg(&out);
	mi_first = 0;
	if (m != NULL && !out)
		(void)m17l_msgr_mark_read(v2_msgr(), m->local);	// opened: read here
}

const ui_scr_def_t m17a_minfo_screen = {
	.name = "m17a-minfo", .flags = 0, .prefix = TRN(M17A_V2_TITLE_INFO, "Message"),
	.key = mi_key, .draw = mi_draw, .enter = mi_enter,
};

// ---- message actions ----
enum { MA_REPLY, MA_QUICK, MA_INFO, MA_RESEND, MA_FAV, MA_READ, MA_SAVEQ, MA_CHAT, MA_DELETE,
#if M17L_REL_POLICY
	MA_STOP,
#endif
	MA_N };
static uint8_t ma_list[MA_N], ma_n;

static uint16_t ma_count(void)
{
	bool out;
	const m17l_msg_t *m = mi_msg(&out);
	ma_n = 0;
	if (m == NULL)
		return 0;
	if (out || m->peer != 0) {		// Phase 19B: nothing can be written to an unknown station
		ma_list[ma_n++] = MA_REPLY;
		ma_list[ma_n++] = MA_QUICK;
	}
	if (ma_from_chat)
		ma_list[ma_n++] = MA_INFO;
	if (out) {
		m17l_ds_info_t d = v2_ds(m, true);
		if (d.state == M17L_DS_FAILED || d.state == M17L_DS_UNCERTAIN)
			ma_list[ma_n++] = MA_RESEND;
#if M17L_REL_POLICY
		if (!M17L_IS_HD(m->via) && m->via != M17L_VIA_VOICE && m->stale == 0 &&
		    (m->state == M17L_MSG_SENDING || m->state == M17L_MSG_QUEUED || m->state == M17L_MSG_AWAITING))
			ma_list[ma_n++] = MA_STOP;
#endif
	}
	ma_list[ma_n++] = MA_FAV;
	if (!out)
		ma_list[ma_n++] = MA_READ;
	if (!(m->flags & M17L_MSG_F_STATUS))
		ma_list[ma_n++] = MA_SAVEQ;
	if (ma_from_chat)
		ma_list[ma_n++] = MA_CHAT;
	ma_list[ma_n++] = MA_DELETE;
	return ma_n;
}

static void ma_item(uint16_t i, ui_item_t *it)
{
	bool out;
	const m17l_msg_t *m = mi_msg(&out);
	if (m == NULL || i >= ma_n)
		return;
	switch (ma_list[i]) {
	case MA_REPLY: str_copy(it->label, sizeof it->label, m->peer == M17L_CONV_BCAST ?
		TR(M17A_MA_WRITE_ALL, "Write to everyone") : (!out && (m->flags & M17L_MSG_F_BCAST)) ?
		TR(M17A_B_REPLY_SENDER, "Reply to the sender only") : TR(M17A_MA_REPLY, "Reply")); break;
	case MA_QUICK: str_copy(it->label, sizeof it->label, TR(M17A_ROW_REPLY_QUICK, "Quick reply")); break;
	case MA_INFO: str_copy(it->label, sizeof it->label, TR(M17A_MA_INFO, "Message information")); break;
	case MA_RESEND: str_copy(it->label, sizeof it->label, TR(M17A_ROW_RESEND, "Send again")); break;
#if M17L_REL_POLICY
	case MA_STOP: str_copy(it->label, sizeof it->label, TR(M17HF_ROW_CANCEL, "Stop sending")); break;
#endif
	case MA_FAV:
		str_copy(it->label, sizeof it->label, m17l_conv_fav_msg(&cs, m->local) ?
			TR(M17A_MA_UNFAV, "Remove from favorites") : TR(M17A_MA_FAV, "Add to favorites"));
		break;
	case MA_READ:
		str_copy(it->label, sizeof it->label, (m->flags & M17L_MSG_F_UNREAD) ? TR(M17A_MA_READ, "Mark as read") :
			TR(M17A_MA_UNREAD, "Mark as unread"));
		break;
	case MA_SAVEQ: str_copy(it->label, sizeof it->label, TR(M17A_MA_SAVEQ, "Save as a quick reply")); break;
	case MA_CHAT: str_copy(it->label, sizeof it->label, TR(M17A_MA_CHAT, "Chat options")); break;
	default:
		str_copy(it->label, sizeof it->label, TR(M17A_ROW_DELETE, "Delete"));
		it->flags |= UI_ITEM_WARN;
		break;
	}
}

static void ma_select(uint16_t i, bool hold)
{
	(void)hold;
	bool out;
	m17l_msgr_t *mg = v2_msgr();
	const m17l_msg_t *m = mi_msg(&out);
	if (m == NULL || mg == NULL || i >= ma_n)
		return;
	switch (ma_list[i]) {
	case MA_REPLY:
		v2_pop_actions();
		compose_open(m->peer, "");
		return;
	case MA_QUICK:
		c_dst = m->peer;
		ui_push(SCR_M17A_QR, 0);
		return;
	case MA_INFO:
		ui_pop();
		ui_push(SCR_M17A_MINFO, 0);
		return;
	case MA_RESEND:
		// the operator's own Send again (Phase 11): never by itself
		ui_toast(m17l_msgr_resend(mg, m->local) ? TR(M17A_TOAST_RESENT, "Sending again") :
			TR(M17A_TOAST_NO_RESEND, "Not now: it is under way or delivered"));
		ui_pop();
		return;
#if M17L_REL_POLICY
	case MA_STOP:
		m17l_rf_msg_stop(m->local, M17L_WHY_STOPPED);
		ui_pop();
		return;
#endif
	case MA_FAV: {
		bool on = !m17l_conv_fav_msg(&cs, m->local);
		if (!m17l_conv_set_fav_msg(&cs, m->local, on))
			ui_toast(TR(M17A_TOAST_FAV_FULL, "Favorites are full: remove one first"));
		else
			ui_toast(on ? TR(M17A_TOAST_FAV_ON, "Added to favorites") : TR(M17A_TOAST_FAV_OFF, "Removed from favorites"));
		ui_dirty();
		return;
	}
	case MA_READ:
		if (m->flags & M17L_MSG_F_UNREAD)
			(void)m17l_msgr_mark_read(mg, m->local);
		else
			(void)m17l_msgr_mark_unread(mg, m->local);
		ui_toast((m->flags & M17L_MSG_F_UNREAD) ? TR(M17A_TOAST_UNREAD, "Marked as unread") :
			TR(M17A_TOAST_READ, "Marked as read"));
		v2_pop_to(SCR_M17A_CHATS);
		return;
	case MA_SAVEQ:
		if (strlen(m->text) > M17L_MSGR_QUICK_LEN) {
			ui_toast(TR(M17A_QA_TOO_LONG, "Too long for a saved reply"));
		} else if (m17l_conv_quick_free(mg) < 0) {
			ui_toast(TR(M17A_TOAST_QR_FULL, "Quick replies are full: delete one first"));
		} else if (m17l_conv_quick_add(mg, m->text) >= 0) {
			ui_toast(TR(M17A_TOAST_QR_SAVED, "Saved as a quick reply"));
		}
		return;
	case MA_CHAT:
		ch_peer = m17l_conv_peer(m);	// Phase 19B: a received broadcast's chat is Everyone
		ca_mode = 1;
		ui_push(SCR_M17A_CACT, 0);
		return;
	default:
		cf_kind = CF_DEL_MSG;
		ui_push(SCR_M17A_CONFIRM, 0);
		return;
	}
}

static const char *ma_body(void)
{
	bool out;
	const m17l_msg_t *m = mi_msg(&out);
	sbuf_t b;
	sb_init(&b, body_text, sizeof body_text);
	if (m != NULL) {
		TO_DISPLAY(m->text, v2_disp, sizeof v2_disp);
		gfx_text_fit_end(ui_layout.small, v2_disp, gfx_width() - 4, v2_line, sizeof v2_line);
		sb_str(&b, v2_line);
	}
	return body_text;
}

const ui_scr_def_t m17a_mact_screen = {
	.name = "m17a-mact", .flags = SF_LIST, .prefix = TRN(M17A_V2_TITLE_MACT, "Message actions"),
	.hint = TRN(HINT_BACK, "Back"), .count = ma_count, .item = ma_item, .select = ma_select, .body = ma_body,
};

// ---- chat actions and the Chats menu ----
enum { CA_OPEN, CA_WRITE, CA_QUICK, CA_READ, CA_FAV, CA_DELETE, CA_NEW, CA_SEARCH, CA_FILTER, CA_CLEAR, CA_QR,
	CA_CLASSIC, CA_VOICE, CA_N };	// CA_VOICE: the simulator's voice message concept only (Phase 19B.6)
static uint8_t ca_list[CA_N], ca_n;

static uint64_t ca_peer(void)
{
	if (ca_mode == 1)
		return ch_peer;
	return ch_n > 0 ? m17l_conv_row_peer(v2_msgr(), ch_rows[ch_focus], v2_draft_peer()) : 0;
}

// The chat has a received message (read marks are for those only)
static bool v2_has_in(uint64_t peer)
{
	m17l_msgr_t *mg = v2_msgr();
	for (unsigned k = 0; mg != NULL && k < mg->n_inbox; k++)
		if (m17l_conv_peer(&mg->inbox[k]) == peer)
			return true;
	return false;
}

static uint16_t ca_count(void)
{
	ca_n = 0;
	if (ca_mode == 0)
		chats_rebuild();
	if (ca_peer() != 0) {
		if (ca_mode == 0)
			ca_list[ca_n++] = CA_OPEN;
		if (m17l_conv_writable(ca_peer())) {
			ca_list[ca_n++] = CA_WRITE;
			ca_list[ca_n++] = CA_QUICK;
		}
		if (v2_has_in(ca_peer()))
			ca_list[ca_n++] = CA_READ;
		ca_list[ca_n++] = CA_FAV;
		ca_list[ca_n++] = CA_DELETE;
	}
	if (ca_mode == 0) {
		ca_list[ca_n++] = CA_NEW;
		ca_list[ca_n++] = CA_SEARCH;
		ca_list[ca_n++] = CA_FILTER;
		ca_list[ca_n++] = CA_CLEAR;
		ca_list[ca_n++] = CA_QR;
		ca_list[ca_n++] = CA_CLASSIC;
#if M17LINK_V2_VOICE_CONCEPT
		ca_list[ca_n++] = CA_VOICE;	// after Classic: the Phase 19A rows keep their places
#endif
	}
	return ca_n;
}

static void ca_item(uint16_t i, ui_item_t *it)
{
	m17l_conv_sum_t s;
	if (i >= ca_n)
		return;
	uint64_t p = ca_peer();
	m17l_conv_summary(v2_msgr(), &cs, p, v2_draft_peer(), v2_now(), &s);
	switch (ca_list[i]) {
	case CA_OPEN: str_copy(it->label, sizeof it->label, TR(M17A_CA_OPEN, "Open chat")); break;
	case CA_WRITE: str_copy(it->label, sizeof it->label, TR(M17A_CA_WRITE, "Write a message")); break;
	case CA_QUICK: str_copy(it->label, sizeof it->label, TR(M17A_ROW_REPLY_QUICK, "Quick reply")); break;
	case CA_READ:
		str_copy(it->label, sizeof it->label, s.unread > 0 ? TR(M17A_CA_READ, "Mark chat as read") :
			TR(M17A_CA_UNREAD, "Mark chat as unread"));
		break;
	case CA_FAV:
		str_copy(it->label, sizeof it->label, s.fav ? TR(M17A_CA_UNFAV, "Remove chat from favorites") :
			TR(M17A_CA_FAV, "Add chat to favorites"));
		break;
	case CA_DELETE:
		str_copy(it->label, sizeof it->label, TR(M17A_CA_DELETE, "Delete chat"));
		it->flags |= UI_ITEM_WARN;
		break;
	case CA_NEW: str_copy(it->label, sizeof it->label, TR(M17A_CA_NEW, "New message")); break;
	case CA_SEARCH: str_copy(it->label, sizeof it->label, TR(M17A_CA_SEARCH, "Search messages")); break;
	case CA_FILTER:
		str_copy(it->label, sizeof it->label, TR(M17A_CA_FILTER, "Show"));
		str_copy(it->value, sizeof it->value, filter_word(cs.filter));
		break;
	case CA_CLEAR: str_copy(it->label, sizeof it->label, TR(M17A_CA_CLEAR, "Clear read messages")); break;
	case CA_QR: str_copy(it->label, sizeof it->label, TR(M17A_CA_QR, "Quick replies")); break;
#if M17LINK_V2_VOICE_CONCEPT
	case CA_VOICE: str_copy(it->label, sizeof it->label, TR(M17A_B_VC_TITLE, "Voice messages (concept)")); break;
#endif
	default: str_copy(it->label, sizeof it->label, TR(M17A_CA_CLASSIC, "Classic conversation list")); break;
	}
}

static void ca_select(uint16_t i, bool hold)
{
	(void)hold;
	m17l_msgr_t *mg = v2_msgr();
	if (i >= ca_n || mg == NULL)
		return;
	uint64_t p = ca_peer();
	m17l_conv_sum_t s;
	m17l_conv_summary(mg, &cs, p, v2_draft_peer(), v2_now(), &s);
	switch (ca_list[i]) {
	case CA_OPEN:
		ui_pop();
		chats_open_focus();
		return;
	case CA_WRITE:
		v2_pop_actions();
		compose_open(p, "");
		return;
	case CA_QUICK:
		c_dst = p;
		ui_push(SCR_M17A_QR, 0);
		return;
	case CA_READ:
		if (s.unread > 0) {
			(void)m17l_conv_mark_read(mg, p);
			ui_toast(TR(M17A_TOAST_READ, "Marked as read"));
		} else {
			// unread again: the newest received message of the chat
			for (unsigned k = 0; k < mg->n_inbox; k++)
				if (m17l_conv_peer(&mg->inbox[k]) == p) {
					(void)m17l_msgr_mark_unread(mg, mg->inbox[k].local);
					break;
				}
			ui_toast(TR(M17A_TOAST_UNREAD, "Marked as unread"));
		}
		v2_pop_to(SCR_M17A_CHATS);
		return;
	case CA_FAV:
		if (!m17l_conv_set_fav_peer(&cs, p, !s.fav))
			ui_toast(TR(M17A_TOAST_FAV_FULL, "Favorites are full: remove one first"));
		else
			ui_toast(!s.fav ? TR(M17A_TOAST_FAV_ON, "Added to favorites") : TR(M17A_TOAST_FAV_OFF, "Removed from favorites"));
		ui_pop();
		return;
	case CA_DELETE:
		ch_peer = p;
		cf_kind = CF_DEL_CHAT;
		ui_push(SCR_M17A_CONFIRM, 0);
		return;
	case CA_NEW:
		v2_pop_actions();
		compose_open(0, "");	// the operator chooses who gets it (FP2, F-07)
		return;
	case CA_SEARCH:
		input_open_search();
		return;
	case CA_FILTER:
		cs.filter = (uint8_t)((cs.filter + 1u) % M17L_CF_COUNT);
		cs.gen++;
		ch_focus = 0;
		ch_focus_peer = 0;
		ui_dirty();
		return;
	case CA_CLEAR:
		cf_kind = CF_CLEAR_READ;
		ui_push(SCR_M17A_CONFIRM, 0);
		return;
	case CA_QR:
		c_dst = 0;
		ui_push(SCR_M17A_QR, 0);
		return;
#if M17LINK_V2_VOICE_CONCEPT
	case CA_VOICE:
		ui_push(SCR_M17A_VCONCEPT, 0);
		return;
#endif
	default:
		ui_push(SCR_M17A_CONV, 0);	// the Phase 11 list stays until the Chats have the field hours (KNOWN_ISSUES.md)
		return;
	}
}

static const char *ca_title(void)
{
	static char t[CODEPLUG_NAME_LEN + 1];
	uint64_t p = ca_peer();
	if (p == 0)
		return NULL;
	(void)v2_who(p, t, sizeof t);
	return t;
}

const ui_scr_def_t m17a_cact_screen = {
	.name = "m17a-cact", .flags = SF_LIST, .prefix = TRN(M17A_V2_TITLE_MENU, "Menu"),
	.hint = TRN(HINT_BACK, "Back"), .count = ca_count, .item = ca_item, .select = ca_select, .title = ca_title,
};

// ---- the confirmation of a removal: Cancel first and focused, so one stray OK removes nothing ----
static unsigned cf_what(void)
{
	m17l_msgr_t *mg = v2_msgr();
	m17l_conv_sum_t s;
	switch (cf_kind) {
	case CF_DEL_CHAT:
		m17l_conv_summary(mg, &cs, ch_peer, 0, v2_now(), &s);
		return s.total;
	case CF_CLEAR_READ:
		return m17l_conv_clear_read_count(mg, &cs);
	default:
		return 1;
	}
}

static uint16_t cf_count(void) { return 2; }

static void cf_item(uint16_t i, ui_item_t *it)
{
	if (i == 0) {
		str_copy(it->label, sizeof it->label, TR(M17A_CF_CANCEL, "Cancel, keep everything"));
		return;
	}
	str_copy(it->label, sizeof it->label, cf_kind == CF_CLEAR_READ ? TR(M17A_CF_CLEAR, "Clear them") :
		TR(M17A_CF_DELETE, "Delete"));
	it->flags |= UI_ITEM_WARN;
	if (cf_kind != CF_DEL_QUICK && cf_what() == 0)
		it->flags |= UI_ITEM_DIM;
}

static const char *cf_body(void)
{
	sbuf_t b;
	char who[CODEPLUG_NAME_LEN + 1];
	m17l_conv_sum_t s;
	sb_init(&b, body_text, sizeof body_text);
	switch (cf_kind) {
	case CF_DEL_CHAT:
		(void)v2_who(ch_peer, who, sizeof who);
		m17l_conv_summary(v2_msgr(), &cs, ch_peer, 0, v2_now(), &s);
		sb_str(&b, TR(M17A_CF_CHAT_Q, "Delete the chat with "));
		sb_str(&b, who);
		sb_str(&b, "?\n");
		sb_u32(&b, s.total, 1);
		sb_str(&b, TR(M17A_CF_N_MSGS, " messages, in and out"));
		if (s.fav_msgs > 0) {
			sb_str(&b, TR(M17A_CF_N_FAV, ", favorites included: "));
			sb_u32(&b, s.fav_msgs, 1);
		}
		sb_chr(&b, '.');
		break;
	case CF_CLEAR_READ:
		sb_str(&b, TR(M17A_CF_CLEAR_Q, "Clear the received messages you have read?"));
		sb_chr(&b, '\n');
		sb_u32(&b, cf_what(), 1);
		sb_str(&b, TR(M17A_CF_CLEAR_N, " messages. Unread, favorite and sent messages stay."));
		break;
	case CF_DEL_QUICK:
		sb_str(&b, TR(M17A_CF_QUICK_Q, "Delete this quick reply?"));
		sb_chr(&b, '\n');
		TO_DISPLAY(qk_text(qp_row), v2_disp, sizeof v2_disp);
		sb_str(&b, v2_disp);
		break;
	default: {
		bool out;
		const m17l_msg_t *m = mi_msg(&out);
		sb_str(&b, TR(M17A_CF_MSG_Q, "Delete this message?"));
		if (m != NULL) {
			sb_chr(&b, '\n');
			TO_DISPLAY(m->text, v2_disp, sizeof v2_disp);
			sb_str(&b, v2_disp);
		}
		break;
	}
	}
	sb_chr(&b, '\n');
	sb_str(&b, TR(M17A_CF_LOCAL, "Only on this radio. It cannot be undone."));
	return body_text;
}

static void cf_select(uint16_t i, bool hold)
{
	(void)hold;
	m17l_msgr_t *mg = v2_msgr();
	if (i == 0 || mg == NULL) {
		ui_pop();
		return;
	}
	static char done[40];	// the toast keeps the pointer
	sbuf_t b;
	sb_init(&b, done, sizeof done);
	unsigned n = 0;
	switch (cf_kind) {
	case CF_DEL_CHAT:
		n = m17l_conv_delete(mg, &cs, ch_peer, false);
		if (d_dst == ch_peer)
			d_text[0] = '\0';	// the chat's draft goes with it
		v2_pop_to(SCR_M17A_CHATS);
		break;
	case CF_CLEAR_READ:
		n = m17l_conv_clear_read(mg, &cs);
		v2_pop_to(SCR_M17A_CHATS);
		break;
	case CF_DEL_QUICK:
		if (qp_row >= QK_HE && m17l_conv_quick_delete(mg, &cs, (unsigned)(qp_row - QK_HE)))
			n = 1;
		v2_pop_to(SCR_M17A_QR);
		ui_toast(n ? TR(M17A_TOAST_DELETED, "Deleted") : TR(M17A_TOAST_NOTHING, "Nothing was deleted"));
		return;
	default:
		n = m17l_conv_delete_msg(mg, &cs, mi_local) ? 1u : 0u;
		v2_pop_to(SCR_M17A_CHAT);
		break;
	}
	sb_str(&b, TR(M17A_TOAST_DELETED_N, "Deleted: "));
	sb_u32(&b, n, 1);
	ui_toast(done);
	ui_dirty();
}

const ui_scr_def_t m17a_confirm_screen = {
	.name = "m17a-confirm", .flags = SF_LIST, .prefix = TRN(M17A_V2_TITLE_CONFIRM, "Are you sure?"),
	.hint = TRN(HINT_BACK, "Back"), .count = cf_count, .item = cf_item, .select = cf_select, .body = cf_body,
};

// ---- search ----
static bool sr_name(void *ctx, uint64_t addr, char *out, size_t cap)
{
	(void)ctx;
	if (!v2_name_of(addr, v2_name))
		return false;
	str_copy(out, cap, v2_name);
	return true;
}

static uint16_t sr_count(void)
{
	sr_n = m17l_conv_search(v2_msgr(), sq, sr_name, NULL, sr_rows);
	return sr_n;
}

static void sr_item(uint16_t i, ui_item_t *it)
{
	const m17l_msg_t *m = i < sr_n ? m17l_conv_msg(v2_msgr(), sr_rows[i]) : NULL;
	if (m == NULL)
		return;
	char who[CODEPLUG_NAME_LEN + 1];
	sbuf_t b;
	(void)v2_who(m->peer, who, sizeof who);
	sb_init(&b, it->label, sizeof it->label);
	// Phase 25B (KI-25.1-5): the label is the message alone, so it is one paragraph in its own direction: a Hebrew
	// preview is cut and marked at its left end, a Latin one at its right end. Before, "4X1LNG: <Hebrew>" was a
	// left-to-right line whose ellipsis landed beside the start of the Hebrew run. Who and when go in the value
	// (mine: "Me" first, as the chat rows say), whole: the preview is the part that gives way
	label_preview(it, &b, m->text);
	sb_init(&b, it->value, sizeof it->value);
	if (m17l_conv_ref_out(sr_rows[i]))
		sb_str(&b, TR(M17A_CV_ME, "Me: "));
	sb_str(&b, who);
	sb_chr(&b, ' ');
	v2_age(&b, m);
}

static void sr_select(uint16_t i, bool hold)
{
	(void)hold;
	const m17l_msg_t *m = i < sr_n ? m17l_conv_msg(v2_msgr(), sr_rows[i]) : NULL;
	if (m == NULL)
		return;
	mi_local = m->local;
	ui_push(SCR_M17A_MINFO, 0);
}

static const char *sr_title(void)
{
	TO_DISPLAY(sq, v2_disp, sizeof v2_disp);
	return v2_disp;
}

const ui_scr_def_t m17a_search_screen = {
	.name = "m17a-search", .flags = SF_LIST, .prefix = TRN(M17A_V2_TITLE_SEARCH, "Search:"),
	.empty = TRN(M17A_V2_SEARCH_NONE, "No message has this text"), .hint = TRN(HINT_BACK, "Back"),
	.count = sr_count, .item = sr_item, .select = sr_select, .title = sr_title,
};

// Called by the keypad editor when its search text is done
static void v2_search_done(const char *utf8)
{
	str_copy(sq, sizeof sq, utf8);
	if (sq[0] != '\0')
		ui_push(SCR_M17A_SEARCH, 0);
}

// ---- quick replies: favorites first, a preview before use, add, delete with a confirmation ----
// Rows: the radio's own replies (favorites first), the built-in ones, then "Add a reply". Use opens Write with the
// text and the destination: Send there is the confirmation, as before (nothing is sent from here)
static uint8_t qr_order[M17L_MSGR_QUICK], qr_own;

static uint16_t qr_count(void)
{
	qr_own = m17l_conv_quick_order(v2_msgr(), &cs, qr_order);
	return (uint16_t)(qr_own + QK_HE + 1u);
}

// The classic list's row of a manager row (0xFFFF: the Add row)
static uint16_t qr_row_of(uint16_t i)
{
	if (i < qr_own)
		return (uint16_t)(QK_HE + qr_order[i]);
	if (i < qr_own + QK_HE)
		return (uint16_t)(i - qr_own);
	return 0xFFFFu;
}

static void qr_item(uint16_t i, ui_item_t *it)
{
	uint16_t r = qr_row_of(i);
	sbuf_t b;
	if (r == 0xFFFFu) {
		str_copy(it->label, sizeof it->label, TR(M17A_QR_ADD, "+ Add a reply"));
		sb_init(&b, it->value, sizeof it->value);
		sb_u32(&b, m17l_conv_quick_used(v2_msgr()), 1);
		sb_chr(&b, '/');
		sb_u32(&b, M17L_MSGR_QUICK, 1);
		if (m17l_conv_quick_free(v2_msgr()) < 0)
			it->flags |= UI_ITEM_DIM;
		return;
	}
	sb_init(&b, it->label, sizeof it->label);
	if (r >= QK_HE && m17l_conv_qfav(&cs, m17l_msgr_quick_id(v2_msgr(), r - QK_HE)))
		sb_str(&b, "* ");
	TO_DISPLAY(qk_text(r), v2_disp, sizeof v2_disp);
	sb_str(&b, v2_disp);
	it->flags |= UI_ITEM_PREVIEW;
	if (r < QK_HE)
		str_copy(it->value, sizeof it->value, TR(M17A_QR_BUILTIN, "built in"));
}

static void qr_select(uint16_t i, bool hold)
{
	(void)hold;
	uint16_t r = qr_row_of(i);
	m17l_msgr_t *mg = v2_msgr();
	if (mg == NULL)
		return;
	if (r == 0xFFFFu) {
		int slot = m17l_conv_quick_free(mg);
		if (slot < 0)
			ui_toast(TR(M17A_TOAST_QR_FULL, "Quick replies are full: delete one first"));
		else
			input_open_quick((unsigned)slot);
		return;
	}
	qp_row = r;
	ui_push(SCR_M17A_QPREV, 0);
}

static void qr_context(uint16_t i)
{
	uint16_t r = qr_row_of(i);
	if (r == 0xFFFFu)
		return;
	qa_row = r;			// the Phase 11 actions: edit, move, delete, restore (own) or copy (built in)
	ui_push(SCR_M17A_QK_ACT, 0);
}

static const char *qr_body(void)
{
	sbuf_t b;
	char who[CODEPLUG_NAME_LEN + 1];
	sb_init(&b, body_text, sizeof body_text);
	sb_str(&b, TR(M17A_QR_FOR, "For: "));
	(void)v2_who(c_dst, who, sizeof who);
	sb_str(&b, c_dst == 0 ? TR(M17A_TO_CHOOSE, "Choose") : who);
	if (m17l_conv_quick_free(v2_msgr()) < 0) {
		sb_chr(&b, '\n');
		sb_str(&b, TR(M17A_QR_FULL, "Storage full: delete a reply to add another."));
	}
	return body_text;
}

#if CONFIG_M17LINK_PREVIEW_MENU
// Phase 25B (overlay 1200): the quick reply manager from the M17 screen (core/m17link/m17link_m17menu.c), set up as the
// Chats menu's "Quick replies" row sets it up: a reply used from it has no destination until the operator chooses one, never the station of
// an earlier chat, and is sent only from the editor's own confirmation, as every message is
void m17a_open_quick_replies(void)
{
	c_dst = 0;
	ui_push(SCR_M17A_QR, 0);
}
#endif

const ui_scr_def_t m17a_qr_screen = {
	.name = "m17a-qr", .flags = SF_LIST, .prefix = TRN(M17A_V2_TITLE_QR, "Quick replies"),
	.hint = TRN(M17A_V2_HINT_QR, "OK preview  # change  Back"), .count = qr_count, .item = qr_item,
	.select = qr_select, .context = qr_context, .body = qr_body,
};

// Phase 19B.3 adds Duplicate, Move up and Move down after Delete, so the Phase 19A rows keep their places
enum { QP_USE, QP_EDIT, QP_FAV, QP_DELETE, QP_DUP, QP_UP, QP_DOWN, QP_N };
static bool qp_own(void) { return qp_row >= QK_HE; }
static uint16_t qp_count(void) { return qp_own() ? (uint16_t)QP_N : 2u; }

static void qp_item(uint16_t i, ui_item_t *it)
{
	switch (i) {
	case QP_USE: str_copy(it->label, sizeof it->label, TR(M17A_QP_USE, "Use in a message")); break;
	case QP_EDIT: str_copy(it->label, sizeof it->label, TR(M17A_QP_EDIT, "Edit it, then send")); break;
	case QP_FAV:
		str_copy(it->label, sizeof it->label, m17l_conv_qfav(&cs, m17l_msgr_quick_id(v2_msgr(), qp_row - QK_HE)) ?
			TR(M17A_MA_UNFAV, "Remove from favorites") : TR(M17A_MA_FAV, "Add to favorites"));
		break;
	case QP_DUP:
		str_copy(it->label, sizeof it->label, TR(M17A_B_QP_DUP, "Duplicate"));
		if (m17l_conv_quick_free(v2_msgr()) < 0)
			it->flags |= UI_ITEM_DIM;
		break;
	case QP_UP:
		str_copy(it->label, sizeof it->label, TR(M17A_QA_UP, "Move up"));
		if (qp_row == QK_HE)
			it->flags |= UI_ITEM_DIM;
		break;
	case QP_DOWN:
		str_copy(it->label, sizeof it->label, TR(M17A_B_QP_DOWN, "Move down"));
		if (qp_row + 1u >= QK_HE + M17L_MSGR_QUICK || m17l_msgr_quick_id(v2_msgr(), qp_row + 1u - QK_HE) == 0)
			it->flags |= UI_ITEM_DIM;
		break;
	default:
		str_copy(it->label, sizeof it->label, TR(M17A_ROW_DELETE, "Delete"));
		it->flags |= UI_ITEM_WARN;
		break;
	}
}

static void qp_select(uint16_t i, bool hold)
{
	(void)hold;
	m17l_msgr_t *mg = v2_msgr();
	const char *t = qk_text(qp_row);
	if (mg == NULL || t[0] == '\0')
		return;
	uint64_t d = c_dst;
	switch (i) {
	case QP_USE:
	case QP_EDIT:
		// Write with the text and the destination; Send there is the operator's confirmation
		v2_pop_actions();
		compose_open(d, t);
		if (i == QP_EDIT)
			input_open();
		return;
	case QP_FAV: {
		uint8_t id = m17l_msgr_quick_id(mg, qp_row - QK_HE);
		bool on = !m17l_conv_qfav(&cs, id);
		if (m17l_conv_set_qfav(&cs, id, on))
			ui_toast(on ? TR(M17A_TOAST_FAV_ON, "Added to favorites") : TR(M17A_TOAST_FAV_OFF, "Removed from favorites"));
		ui_dirty();
		return;
	}
	case QP_DUP: {
		// Phase 19B.3: a copy just below, to edit into a variant. Local only: nothing is sent
		int at = m17l_conv_quick_dup(mg, (unsigned)(qp_row - QK_HE));
		if (at < 0) {
			ui_toast(TR(M17A_TOAST_QR_FULL, "Quick replies are full: delete one first"));
		} else {
			ui_toast(TR(M17A_B_TOAST_DUP, "Copy added below"));
			qp_row = (uint16_t)(QK_HE + (unsigned)at);	// the preview follows the copy
		}
		ui_dirty();
		return;
	}
	case QP_UP:
	case QP_DOWN: {
		unsigned sl = (unsigned)(qp_row - QK_HE);
		bool ok = i == QP_UP ? sl > 0 && m17l_msgr_quick_move(mg, sl, sl - 1u) : m17l_conv_quick_move_down(mg, sl);
		if (ok)
			qp_row = (uint16_t)(i == QP_UP ? qp_row - 1u : qp_row + 1u);	// the preview follows the reply
		else
			ui_toast(i == QP_UP ? TR(M17A_B_TOAST_TOP, "Already first") : TR(M17A_B_TOAST_LAST, "Already last"));
		ui_dirty();
		return;
	}
	default:
		cf_kind = CF_DEL_QUICK;
		ui_push(SCR_M17A_CONFIRM, 0);
		return;
	}
}

static const char *qp_body(void)
{
	sbuf_t b;
	const char *t = qk_text(qp_row);
	sb_init(&b, body_text, sizeof body_text);
	TO_DISPLAY(t, v2_disp, sizeof v2_disp);
	sb_str(&b, v2_disp);
	sb_chr(&b, '\n');
	sb_u32(&b, (uint32_t)strlen(t), 1);
	sb_chr(&b, '/');
	sb_u32(&b, qp_own() ? M17L_MSGR_QUICK_LEN : M17L_MSGR_TEXT, 1);
	sb_str(&b, qp_own() ? TR(M17A_QA_MINE, " bytes, my reply") : TR(M17A_QA_BUILTIN, " bytes, built in"));
	if (qp_own()) {		// Phase 19B.3: its place in the list
		sb_str(&b, ", ");
		sb_u32(&b, (uint32_t)(qp_row - QK_HE + 1u), 1);
		sb_chr(&b, '/');
		sb_u32(&b, m17l_conv_quick_used(v2_msgr()), 1);
	}
	return body_text;
}

const ui_scr_def_t m17a_qprev_screen = {
	.name = "m17a-qprev", .flags = SF_LIST, .prefix = TRN(M17A_V2_TITLE_QPREV, "Quick reply"),
	.hint = TRN(HINT_BACK, "Back"), .count = qp_count, .item = qp_item, .select = qp_select, .body = qp_body,
};

#if M17LINK_V2_VOICE_CONCEPT
// ======================= voice messages in the Chats: CONCEPT (Phase 19B.6, simulator only) =======================
// docs/phase19b/VOICE_UI_PROPOSAL.md. How a voice message could look in a chat: its icon, duration, direction, Play
// and Stop, and the three ways it can be unusable. The entries are synthetic metadata in flash: no audio is recorded,
// decoded, played or sent, and no firmware profile defines M17LINK_V2_VOICE_CONCEPT (messenger_sim.py does). "Play"
// only moves a made-up position on the screen. Session 3 owns the audio side (INTEGRATION_REQUESTS.md IR-19B-4)
enum { VC_OK, VC_INCOMPLETE, VC_UNAVAILABLE, VC_CODEC };
typedef struct {
	const char *call;	// the other station, or "ALL"
	bool out;
	uint16_t secs;		// 0: not known
	uint8_t state;		// VC_*
	uint16_t age_s;
} vc_item_t;
static const vc_item_t vc_items[] = {
	{ "4X1ABC", false, 12, VC_OK, 40 },
	{ "4Z5XYZ", true, 7, VC_OK, 95 },
	{ "MM9PDY", false, 23, VC_INCOMPLETE, 300 },
	{ "4X5EEE", false, 0, VC_UNAVAILABLE, 900 },
	{ "4X1LNG", false, 9, VC_CODEC, 3600 },
};
#define VC_N	((uint8_t)(sizeof vc_items / sizeof vc_items[0]))
static uint8_t vc_focus, vc_playing = 0xFFu;
static uint16_t vc_pos;			// the made-up play position, seconds

static void vc_mic(int x, int y, int h, color_t c)
{
	int w = h / 2 > 4 ? h / 2 : 4;
	gfx_round_fill(x + (h - w) / 2, y, w, h * 2 / 3, c);		// the capsule
	gfx_hline(x + 1, y + h * 2 / 3 + 1, h - 2, c);			// the cradle
	gfx_fill(x + h / 2 - 1, y + h * 2 / 3 + 1, 2, h / 3, c);	// the stand
}

static void vc_time(sbuf_t *b, uint16_t s)
{
	sb_u32(b, s / 60u, 1);
	sb_chr(b, ':');
	sb_u32(b, s % 60u, 2);
}

static void vc_draw(void)
{
	const ui_layout_t *L = &ui_layout;
	const font_t *f = L->small;
	int w = gfx_width();
	gfx_clear(ui_col.bg);
	int y = ui_draw_top(ui_view(), &ui_st, TR(M17A_B_VC_TITLE, "Voice messages (concept)"), NULL);
	// the concept label: never mistaken for a working feature
	const char *note = TR(M17A_B_VC_NOTE, "Demo without audio");
	gfx_fill(0, y, w, f->h + 2, ui_col.warn);
	gfx_text(f, v2_x(2, gfx_text_width(f, note)), y + 1, note, ui_col.bg);
	y += f->h + 4;
	int rh = 2 * f->h + 8, bw = w * 3 / 4;
	for (uint8_t k = 0; k < VC_N && y + rh <= L->hint_y; k++) {
		const vc_item_t *v = &vc_items[k];
		int x = v->out ? w - bw - 4 : 4;
		if (v2_rtl())
			x = w - x - bw;
		bool focus = k == vc_focus, usable = v->state == VC_OK || v->state == VC_INCOMPLETE;
		if (v->out)
			gfx_round_fill(x, y, bw, rh - 4, ui_col.hint_bg);
		gfx_rect(x, y, bw, rh - 4, focus ? ui_col.focus : ui_col.line);
		color_t c = usable ? ui_col.fg : ui_col.dim;
		bool rtl = v2_rtl();
		int ix = rtl ? x + bw - 4 - f->h : x + 4;	// the icon at the bubble's reading start
		vc_mic(ix, y + 3, f->h, c);
		char t[48];
		sbuf_t b;
		sb_init(&b, t, sizeof t);
		if (vc_playing == k) {
			sb_str(&b, TR(M17A_B_VC_PLAYING, "Playing "));
			vc_time(&b, vc_pos);
			sb_chr(&b, '/');
		}
		if (v->secs != 0)
			vc_time(&b, v->secs);
		else
			sb_str(&b, "-:--");
		int tw = gfx_text_width(f, t);
		gfx_text(f, rtl ? ix - 4 - tw : ix + f->h + 4, y + 3, t, c);
		// the second line: who and the state
		sb_init(&b, t, sizeof t);
		if (!v->out) {
			sb_str(&b, v->call);
			sb_str(&b, "  ");
		}
		switch (v->state) {
		case VC_INCOMPLETE: sb_str(&b, TR(M17A_B_VC_CUT, "incomplete")); break;
		case VC_UNAVAILABLE: sb_str(&b, TR(M17A_B_VC_GONE, "recording unavailable")); break;
		case VC_CODEC: sb_str(&b, TR(M17A_B_VC_CODEC, "codec not supported")); break;
		default: sb_str(&b, v->out ? TR(M17A_B_VC_OUT, "sent") : TR(M17A_B_VC_IN, "received")); break;
		}
		gfx_text_fit_end(f, t, bw - 8, v2_line, sizeof v2_line);
		int lw = gfx_text_width(f, v2_line);
		gfx_text(f, rtl ? x + bw - 4 - lw : x + 4, y + 4 + f->h, v2_line,
			v->state == VC_OK ? ui_col.dim : ui_col.warn);
		y += rh;
	}
	ui_draw_banner(&ui_st);
	ui_draw_bottom(&ui_st, vc_playing != 0xFFu ? TR(M17A_B_VC_HINT_STOP, "OK stop  Back") :
		TR(M17A_B_VC_HINT, "OK play  Back"));
}

static bool vc_key(const input_event_t *ev)
{
	if (v2_move(ev, &vc_focus, VC_N)) {
		ui_dirty();
		return true;
	}
	if (ev->gesture != GESTURE_PRESS || ev->action != ACT_SELECT)
		return false;
	const vc_item_t *v = &vc_items[vc_focus];
	if (vc_playing == vc_focus) {
		vc_playing = 0xFFu;			// Stop
	} else if (v->state == VC_UNAVAILABLE) {
		ui_toast(TR(M17A_B_VC_TOAST_GONE, "This recording is not on the radio"));
	} else if (v->state == VC_CODEC) {
		ui_toast(TR(M17A_B_VC_TOAST_CODEC, "This radio cannot play this codec"));
	} else {
		vc_playing = vc_focus;			// Play: a made-up position only
		vc_pos = v->secs / 3u;
	}
	ui_dirty();
	return true;
}

static void vc_enter(void)
{
	vc_focus = 0;
	vc_playing = 0xFFu;
}

const ui_scr_def_t m17a_vconcept_screen = {
	.name = "m17a-vconcept", .flags = 0, .prefix = TRN(M17A_B_VC_TITLE, "Voice messages (concept)"),
	.key = vc_key, .draw = vc_draw, .enter = vc_enter,
};
#endif

// ---- the simulator's expect: keys (tests/host/sim/m17l_apps_sim.c, m17a_cv_<key>) ----
bool m17a_chats_expect(const char *key, char *got, size_t cap);
bool m17a_chats_expect(const char *key, char *got, size_t cap)
{
	sbuf_t b;
	sb_init(&b, got, cap);
	m17l_msgr_t *mg = v2_msgr();
	if (strcmp(key, "filter") == 0) {
		sb_str(&b, m17l_conv_filter_name(cs.filter));
	} else if (strcmp(key, "n") == 0) {
		chats_rebuild();
		sb_u32(&b, ch_n, 1);
	} else if (strcmp(key, "favpeers") == 0 || strcmp(key, "favmsgs") == 0) {
		unsigned n = 0;
		for (unsigned i = 0; i < M17L_CONV_FAV_PEERS && key[3] == 'p'; i++)
			n += cs.fav_peer[i] != 0;
		for (unsigned i = 0; i < M17L_CONV_FAV_MSGS && key[3] == 'm'; i++)
			n += cs.fav_msg[i] != 0;
		sb_u32(&b, n, 1);
	} else if (strcmp(key, "qfav") == 0) {
		unsigned n = 0;
		for (unsigned i = 0; i < M17L_MSGR_QUICK; i++)
			n += cs.qfav[i] != 0;
		sb_u32(&b, n, 1);
	} else if (strcmp(key, "ds") == 0) {	// the newest sent message's Phase 19A state
		const m17l_msg_t *m = mg != NULL ? m17l_msgr_sent_at(mg, 0) : NULL;
		sb_str(&b, m != NULL ? m17l_ds_name(v2_ds(m, true).state) : "none");
	} else if (strcmp(key, "peer") == 0) {	// the open chat
		char call[12];
		m17l_addr_text(ch_peer, call);
		sb_str(&b, call);
	} else if (strcmp(key, "first") == 0) {	// the first conversation of the list
		char call[12];
		chats_rebuild();
		m17l_addr_text(ch_n > 0 ? m17l_conv_row_peer(mg, ch_rows[0], v2_draft_peer()) : 0, call);
		sb_str(&b, ch_n > 0 ? call : "none");
#if M17LINK_V2_VOICE_CONCEPT
	} else if (strcmp(key, "vplay") == 0) {	// the concept's playing entry (none, or its index)
		if (vc_playing == 0xFFu)
			sb_str(&b, "none");
		else
			sb_u32(&b, vc_playing, 1);
#endif
	} else if (strcmp(key, "sr") == 0) {	// Phase 19B: the search's result count for the text last searched
		sb_u32(&b, sr_count(), 1);
	} else if (strcmp(key, "qrow") == 0) {	// Phase 19B: the slot the quick reply preview shows
		sb_u32(&b, qp_row >= QK_HE ? (uint32_t)(qp_row - QK_HE) : 99u, 1);
	} else if (strcmp(key, "draft") == 0) {
		sb_str(&b, d_text[0] != '\0' ? "yes" : "no");
	} else {
		return false;
	}
	return true;
}
#endif /* M17LINK_CHATS_H */
