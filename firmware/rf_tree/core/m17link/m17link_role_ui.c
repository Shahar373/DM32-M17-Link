// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Device role selector and Gateway status screen (overlay 1680, CONFIG_M17LINK_ROLE, EXPERIMENTAL;
// docs/post-rc1/DEVICE_ROLES.md). Handheld is the default after every power-up: the role is not stored (no approved
// storage in Preview). Selecting a role authorizes nothing: it does not arm host TX, does not transmit, and every
// existing gate stays as it is. Changing it drops host TX rights. The status screen shows only values the firmware
// reports: a value with no source reads UNKNOWN, never a made-up default.
#include "config.h"

#if CONFIG_M17LINK_ROLE
#include <string.h>
#include "ui/ui.h"
#include "ui/ui_screens.h"
#include "ui/ui_nav.h"
#include "ui/ui_svc.h"
#include "ui/i18n.h"
#include "ui/fmt.h"
#include "m17link/m17link_role_ui.h"
#include "../../m17link_apps/m17l_apps.h"

// ----------------------------------------------------------------------------------------------------- role selector
#if CONFIG_M17LINK_ROLE_AUTO
enum { RR_AUTO, RR_ALONE, RR_GATEWAY, RR_STATUS, RR_N };	// the first three are M17L_POLICY_*
#else
enum { RR_HANDHELD, RR_GATEWAY, RR_PC, RR_STATUS, RR_N };
#endif

static const char *role_word(uint8_t role)
{
	switch (role) {
#if CONFIG_M17LINK_ROLE_AUTO
	case M17L_DEVROLE_HANDHELD: return TR(M17N_ROLE_ALONE, "Standalone");
#else
	case M17L_DEVROLE_HANDHELD: return TR(M17R_ROLE_HANDHELD, "Handheld");
#endif
	case M17L_DEVROLE_GATEWAY: return TR(M17R_ROLE_GATEWAY, "Gateway");
	case M17L_DEVROLE_PC: return TR(M17R_ROLE_PC, "PC / Terminal");
	default: return TR(M17R_UNKNOWN, "UNKNOWN");
	}
}

#if CONFIG_M17LINK_ROLE_AUTO
static const char *why_word(uint8_t why)
{
	static const tr_id_t w[M17L_ROLEWHY_BUSY + 1] = {
		[M17L_ROLEWHY_NONE] = TRN(M17N_WHY_NONE, "Computer attached"),
		[M17L_ROLEWHY_MANUAL] = TRN(M17N_WHY_MANUAL, "Chosen by hand"),
		[M17L_ROLEWHY_NO_SESSION] = TRN(M17N_WHY_NO_SESSION, "No computer"),
		[M17L_ROLEWHY_NOT_DECLARED] = TRN(M17N_WHY_NOT_DECLARED, "Not a gateway"),
		[M17L_ROLEWHY_NOT_ATTACHED] = TRN(M17N_WHY_NOT_ATTACHED, "Did not attach"),
		[M17L_ROLEWHY_CALLSIGN] = TRN(M17N_WHY_CALLSIGN, "Other callsign"),
		[M17L_ROLEWHY_CAPS] = TRN(M17N_WHY_CAPS, "Old program"),
		[M17L_ROLEWHY_STALE] = TRN(M17N_WHY_STALE, "Computer silent"),
		[M17L_ROLEWHY_LOCAL_PTT] = TRN(M17N_WHY_LOCAL_PTT, "Your PTT"),
		[M17L_ROLEWHY_BUSY] = TRN(M17N_WHY_BUSY, "After this call"),
	};
	return why <= M17L_ROLEWHY_BUSY ? tr(w[why]) : TR(M17R_UNKNOWN, "UNKNOWN");
}
#endif

#if CONFIG_M17LINK_NAV4
// The Device role row's value on the Settings menu and the Now page
void m17r_role_value(ui_item_t *it)
{
	m17l_gwstat_t s;
	if (!m17r_svc_status(&s))
		return;
#if CONFIG_M17LINK_ROLE_AUTO
	m17r_auto_t a;
	m17r_svc_auto(&a);
	if (a.policy == M17L_POLICY_AUTO) {	// "Auto: Standalone": the choice, and what it comes to now
		sbuf_t b;
		sb_init(&b, it->value, sizeof it->value);
		sb_str(&b, TR(M17N_ROLE_AUTO_IS, "Auto: "));
		sb_str(&b, role_word(s.role));
		return;
	}
	if (a.policy == M17L_POLICY_STANDALONE) {	// not kept: Automatic again after a restart
		str_copy(it->value, sizeof it->value, TR(M17N_ALONE_TEMP, "Standalone for now"));
		return;
	}
#endif
	str_copy(it->value, sizeof it->value, role_word(s.role));
}
#endif

static uint16_t rr_count(void) { return RR_N; }

static void rr_item(uint16_t i, ui_item_t *it)
{
	m17l_gwstat_t s;
	bool have = m17r_svc_status(&s);
	if (i == RR_STATUS) {
		str_copy(it->label, sizeof it->label, TR(M17R_TITLE_STATUS, "Gateway status"));
		return;
	}
	if (i >= RR_STATUS)
		return;
#if CONFIG_M17LINK_ROLE_AUTO
	m17r_auto_t a;
	m17r_svc_auto(&a);
	str_copy(it->label, sizeof it->label, i == RR_AUTO ? TR(M17N_ROLE_AUTO, "Automatic") :
						i != RR_ALONE ? role_word(M17L_DEVROLE_GATEWAY) :
						a.policy == i ? TR(M17N_ALONE_TEMP, "Standalone for now") :	// "Selected" takes room
								TR(M17N_ALONE_UNTIL, "Standalone until restart"));
	have = have && a.policy == i;
	s.role = (uint8_t)i;
#else
	str_copy(it->label, sizeof it->label, role_word((uint8_t)i));
#endif
	if (have && s.role == i)
		str_copy(it->value, sizeof it->value, TR(M17R_SELECTED, "Selected"));
}

static void rr_select(uint16_t i, bool hold)
{
	(void)hold;
	if (i == RR_STATUS) {
		ui_push(SCR_M17L_GWSTAT, 0);
		return;
	}
	if (i >= RR_STATUS)
		return;
#if CONFIG_M17LINK_ROLE_AUTO
	m17r_auto_t a;
	m17r_svc_auto(&a);
	if (a.policy == i)
		return;
	if (m17r_svc_set_role((uint8_t)i))
		ui_toast(i == RR_AUTO ? TR(M17N_TOAST_AUTO, "Role: Automatic") : i == RR_ALONE ? TR(M17N_ALONE_UNTIL, "Standalone until restart") :
			 TR(M17R_TOAST_GATEWAY, "Role: Gateway"));
	else
		ui_toast(TR(M17R_TOAST_REFUSED, "Role not changed"));
	return;
#else
	m17l_gwstat_t s;
	if (m17r_svc_status(&s) && s.role == i)
		return;
	if (m17r_svc_set_role((uint8_t)i))
		ui_toast(i == M17L_DEVROLE_HANDHELD ? TR(M17R_TOAST_HANDHELD, "Role: Handheld") :
			 i == M17L_DEVROLE_GATEWAY ? TR(M17R_TOAST_GATEWAY, "Role: Gateway") :
			 TR(M17R_TOAST_PC, "Role: PC / Terminal"));
	else
		ui_toast(TR(M17R_TOAST_REFUSED, "Role not changed"));
#endif
}

static const char *rr_body(void)
{
#if CONFIG_M17LINK_ROLE_AUTO
	return TR(M17N_ROLE_BODY, "Automatic: Gateway only while a gateway program is attached. A role never allows transmission. "
		  "Standalone lasts until a restart.");
#elif CONFIG_M17LINK_FP21
	return TR(M17R_ROLE_BODY_KEPT, "Experimental. A role never allows transmission. Host TX still needs your answer, "
		  "and changing the role drops it. The role is kept after a restart.");
#else
	return TR(M17R_ROLE_BODY, "Experimental. A role never allows transmission. Host TX still needs your answer, and changing the role drops it. Handheld again after every power-up.");
#endif
}

const ui_scr_def_t m17r_role_screen = {
	.name = "m17r-role", .flags = SF_LIST, .prefix = TRN(M17R_TITLE_ROLE, "Device role"),
	.hint = TRN(HINT_OK_CHOOSE_BACK_CANCELS, "OK choose  Back cancel"),
	.count = rr_count, .item = rr_item, .select = rr_select, .body = rr_body,
};

// ----------------------------------------------------------------------------------------------------- Gateway status
// The authorization row comes second: it is the one an operator must not have to scroll for
enum { GS_ROLE, GS_AUTH, GS_HOST,
#if CONFIG_M17LINK_ROLE_AUTO
       GS_WHY,
#endif
       GS_LINK, GS_HOST_ROLE, GS_OWNER, GS_CAPS, GS_CHANNEL, GS_HEARD, GS_RX, GS_TX, GS_ERRORS, GS_N };

static m17l_gwstat_t gs;
static bool gs_have;

static void gs_refresh(void) { gs_have = m17r_svc_status(&gs); }

static uint16_t gs_count(void)
{
	gs_refresh();
	return GS_N;
}

static void put_unknown(ui_item_t *it)
{
	str_copy(it->value, sizeof it->value, TR(M17R_UNKNOWN, "UNKNOWN"));
	it->flags |= UI_ITEM_DIM;
}

static void gs_item(uint16_t i, ui_item_t *it)
{
	sbuf_t b;
	static const tr_id_t labels[GS_N] = {
		TRN(M17R_ROW_ROLE, "Role"), TRN(M17R_ROW_AUTH, "Host TX"), TRN(M17R_ROW_HOST, "Host"),
#if CONFIG_M17LINK_ROLE_AUTO
		TRN(M17N_ROLE_AUTO, "Automatic"),
#endif
		TRN(M17R_ROW_LINK, "Link"),
		TRN(M17R_ROW_HOST_ROLE, "Host role"), TRN(M17R_ROW_OWNER, "Receipts"), TRN(M17R_ROW_CAPS, "Capabilities"), TRN(M17R_ROW_CHANNEL, "Channel"),
		TRN(M17R_ROW_HEARD, "Last heard"), TRN(M17R_ROW_RX, "RX"), TRN(M17R_ROW_TX, "TX"), TRN(M17R_ROW_ERRORS, "Errors"),
	};
	if (i >= GS_N)
		return;
	str_copy(it->label, sizeof it->label, tr(labels[i]));
	sb_init(&b, it->value, sizeof it->value);
	if (i == GS_ROLE) {
		sb_str(&b, gs_have ? role_word(gs.role) : TR(M17R_UNKNOWN, "UNKNOWN"));
		return;
	}
	if (!gs_have) {
		put_unknown(it);
		return;
	}
	switch (i) {
	case GS_HOST:
		if (!(gs.valid & M17L_GWS_V_SESSION))
			put_unknown(it);
		else
			sb_str(&b, gs.held ? TR(M17R_HOST_HELD, "Disconnected, RX held") :
				   gs.session ? TR(M17R_HOST_UP, "Connected") : TR(M17R_HOST_DOWN, "Disconnected"));
		break;
#if CONFIG_M17LINK_ROLE_AUTO
	case GS_WHY: {
		m17r_auto_t a;
		m17r_svc_auto(&a);
		sb_str(&b, why_word(a.why));
		break;
	}
#endif
	case GS_LINK:
		if (!(gs.valid & M17L_GWS_V_OWNER))
			put_unknown(it);
		else if (gs.link == M17L_LINK_DEGRADED) {
			sb_str(&b, TR(M17R_LINK_DEGRADED, "Degraded"));
			sb_str(&b, ": ");
			sb_str(&b, (gs.link_why & M17L_LINKWHY_MISMATCH) ? TR(M17R_WHY_MISMATCH, "role mismatch") :
				   (gs.link_why & M17L_LINKWHY_INHIBIT) ? TR(M17R_WHY_INHIBIT, "TX inhibit") :
				   TR(M17R_WHY_NOCHAN, "no channel data"));
			it->flags |= UI_ITEM_WARN;
		} else
			sb_str(&b, gs.link == M17L_LINK_HELD ? TR(M17R_HOST_HELD, "Disconnected, RX held") :
				   gs.link == M17L_LINK_CONNECTED ? TR(M17R_HOST_UP, "Connected") : TR(M17R_HOST_DOWN, "Disconnected"));
		break;
	case GS_OWNER:
		if (!(gs.valid & M17L_GWS_V_OWNER))
			put_unknown(it);
		else
			sb_str(&b, gs.ack_owner == M17L_OWNER_HOST ? TR(M17R_OWN_HOST, "Host (gateway)") :
				   TR(M17R_OWN_RADIO, "This radio"));
		break;
	case GS_HOST_ROLE:
		if (!(gs.valid & M17L_GWS_V_HOSTROLE) || !gs.session)
			put_unknown(it);
		else
			sb_str(&b, gs.host_role == 1 ? TR(M17R_ROLE_GATEWAY, "Gateway") : TR(M17R_HOST_ROLE_NONE, "Not declared"));
		break;
	case GS_CAPS:
		if (!(gs.valid & M17L_GWS_V_SESSION))
			put_unknown(it);
		else {
			static const char hex[] = "0123456789ABCDEF";
			sb_str(&b, "0x");
			for (int sh = 12; sh >= 0; sh -= 4)
				sb_chr(&b, hex[(gs.caps >> sh) & 15u]);
		}
		break;
	case GS_CHANNEL:
		if (!(gs.valid & M17L_GWS_V_CHANNEL))
			put_unknown(it);
		else
			sb_str(&b, gs.rx_active ? TR(M17R_CH_RX, "Receiving") : gs.channel_busy ? TR(M17R_CH_BUSY, "Busy") :
				   TR(M17R_CH_CLEAR, "Clear"));
		break;
	case GS_HEARD:
		if (!(gs.valid & M17L_GWS_V_LAST_RX))
			str_copy(it->value, sizeof it->value, TR(M17R_NOTHING, "None yet")), it->flags |= UI_ITEM_DIM;
		else {
			char call[12];
			m17l_addr_text(gs.last_rx_src, call);
			sb_str(&b, call);
			sb_chr(&b, ' ');
			uint32_t s = gs.last_rx_age_ms / 1000u;
			sb_u32(&b, s < 60 ? s : s < 3600 ? s / 60u : s / 3600u, 1);
			sb_chr(&b, s < 60 ? 's' : s < 3600 ? 'm' : 'h');
		}
		break;
	case GS_RX:
		sb_u32(&b, gs.rx_lsf, 1);
		sb_str(&b, TR(M17R_CALLS, " calls "));
		sb_u32(&b, gs.rx_packets, 1);
		sb_str(&b, TR(M17R_PKTS, " pkts"));
		break;
	case GS_TX:
		sb_u32(&b, gs.tx_packets, 1);
		sb_str(&b, TR(M17R_PKTS, " pkts"));
		sb_chr(&b, ' ');
		sb_u32(&b, gs.tx_streams, 1);
		sb_str(&b, TR(M17R_STREAMS, " streams"));
		break;
	case GS_ERRORS: {
		uint32_t e = gs.err_ring_drops + gs.err_untrusted + gs.err_tx_rejected + gs.err_tx_refused +
			     gs.err_stream_aborts + gs.err_protocol;
		sb_u32(&b, e, 1);
		if (e != 0) {
			sb_str(&b, " (");
			sb_u32(&b, gs.err_ring_drops, 1);
			sb_str(&b, TR(M17R_E_DROP, " drop "));
			sb_u32(&b, gs.err_tx_refused + gs.err_tx_rejected, 1);
			sb_str(&b, TR(M17R_E_REFUSED, " refused"));
			sb_chr(&b, ')');
			it->flags |= UI_ITEM_WARN;
		}
		break;
	}
	case GS_AUTH:
		sb_str(&b, gs.auth == M17L_AUTH_ARMED ? TR(M17R_AUTH_ARMED, "ARMED") :
			   gs.auth == M17L_AUTH_ASKED ? TR(M17R_AUTH_ASKED, "Asked, waiting for you") :
			   gs.auth == M17L_AUTH_INHIBITED ? TR(M17R_AUTH_INHIBIT, "Blocked (TX inhibit)") :
			   gs.auth == M17L_AUTH_NO_SESSION ? TR(M17R_AUTH_NOHOST, "Off (no host)") : TR(M17R_AUTH_OFF, "Off"));
		if (gs.auth == M17L_AUTH_ARMED)
			it->flags |= UI_ITEM_WARN;
		break;
	}
}

static const char *gs_body(void)
{
	return TR(M17R_STATUS_BODY, "Read only. UNKNOWN: not reported.");
}

const ui_scr_def_t m17r_status_screen = {
	.name = "m17r-status", .flags = SF_LIST, .prefix = TRN(M17R_TITLE_STATUS, "Gateway status"),
	.hint = TRN(HINT_BACK, "Back"), .count = gs_count, .item = gs_item, .body = gs_body,
};

void m17r_open_role(void) { ui_push(SCR_M17L_ROLE, 0); }
void m17r_open_status(void) { ui_push(SCR_M17L_GWSTAT, 0); }

#endif
