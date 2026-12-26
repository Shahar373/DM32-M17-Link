// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// uiSim's Device role / Gateway status (overlay 1680): the REAL m17l_port_t, m17_tnc and m17l_role_t, driven by
// SYNTHETIC host frames and a synthetic radio (nothing is transmitted: the TX submit refuses). Included by
// sim/ui_sim.c like m17l_devdiag_sim.c. Script words (ui_sim.c):
//   roles                  open Device role         gw                  open Gateway status
//   role:handheld|gateway|pc   select it (the radio's own keys)
//   host:up                the host sends GET_INFO (declares the gateway role)   host:down  30 s of silence (cable out, crash, reboot)
//   host:ask               the host asks to transmit; the operator has not answered   host:arm  ... and the operator says yes
//   host:disarm            the host's own disarm   host:keys  the question was answered with an injected key (refused)
//   heard:<call>           a call from that station was received    flood   more received frames than the ring holds
//   chan:busy|rx|clear|unknown   what the radio reports of the channel   inhibit:on|off   the radio's TX inhibit
//   nogw                   no Gateway metadata in this build (channel and host role read UNKNOWN)
//   host:attach            the gateway program attaches (overlay 3300)   localptt   the operator presses and releases PTT
#if CONFIG_M17LINK_ROLE
#include "m17link/m17link_role_ui.h"

static m17l_port_t rs_port;
static m17l_role_t rs_role;
static bool rs_init, rs_busy, rs_rx, rs_inhibit, rs_chan_known = true, rs_gw = true;

#if CONFIG_M17LINK_ROLE_AUTO
static m17l_autorole_t rs_auto;
static m17l_ar_env_t rs_env;
static uint32_t rs_nonce;
static bool rs_withdraw(void *c) { (void)c; return false; }
static uint8_t rs_packet(void *c) { (void)c; return M17_TNC_PKT_REFUSED; }
static bool rs_hold(void *c) { (void)c; return m17l_ar_hold(&rs_auto); }
static size_t rs_op(void *c, uint8_t op, const uint8_t *a, const uint8_t **out) { (void)c; return m17l_ar_op(&rs_auto, &rs_role, &rs_port, &rs_env, op, a, out); }
#endif

static uint32_t rs_now(void *c) { (void)c; return now_ms; }
static bool rs_submit(void *c, uint64_t d, uint8_t t, const uint8_t *p, size_t n) { (void)c; (void)d; (void)t; (void)p; (void)n; return false; }
static void rs_station(void *c, uint64_t *own, uint8_t *can, uint32_t *gen) { (void)c; *own = 0x2A3B4Cull; *can = 3; *gen = 1; }
static void rs_radio(void *c, m17_tnc_radio_t *o)
{
	(void)c;
	memset(o, 0, sizeof *o);
	o->valid = M17_TNC_RS_INHIBIT;
	o->inhibit = rs_inhibit;
	if (rs_chan_known) {
		o->valid |= M17_TNC_RS_CHANNEL;
		o->channel_busy = rs_busy || rs_rx;
		o->rx_active = rs_rx;
	}
}

#if M17L_GW_META
static int8_t rs_rssi(void *c) { (void)c; return M17L_META_RSSI_UNKNOWN; }
#endif

static uint64_t rs_enc(const char *s)
{
	uint64_t v = 0;
	for (size_t i = strlen(s); i-- > 0;) {
		char ch = s[i];
		int k = ch >= 'A' && ch <= 'Z' ? ch - 'A' + 1 : ch >= '0' && ch <= '9' ? ch - '0' + 27 : ch == '-' ? 37 : ch == '/' ? 38 : 39;
		v = v * 40 + (uint64_t)k;
	}
	return v;
}

static void rs_start(void)
{
	static const m17l_ops_t ops = { .now_ms = rs_now, .submit_packet = rs_submit, .station = rs_station, .radio_status = rs_radio,
#if M17L_GW_META
		.rx_rssi = rs_rssi,
#endif
#if CONFIG_M17LINK_ROLE_AUTO
		.withdraw = rs_withdraw, .packet_state = rs_packet, .role_op = rs_op, .role_hold = rs_hold,
#endif
	};
	m17_tnc_config_t cfg = { 0, 0, M17L_CAP_RX_STREAM | M17L_CAP_RX_PACKET | M17L_CAP_TX_PACKET | M17L_CAP_STATUS_EXT, 10, "uiSim", "sim" };
	m17l_port_init(&rs_port, &ops, &cfg);
	m17l_role_init(&rs_role);
#if CONFIG_M17LINK_ROLE_AUTO
	m17l_ar_init(&rs_auto, &rs_env);
#endif
	rs_init = true;
}

static void rs_ctl(uint8_t op, const uint8_t *a, size_t n)
{
	uint8_t b[32], out[80], seq = 7;
#if CONFIG_M17LINK_ROLE_AUTO
	static uint8_t next;
	seq = ++next;
#endif
	size_t k = m17l_ctl_build(op, seq, a, n, b, sizeof b);
	size_t e = kiss_encode(0, KISS_CMD_SETHARDWARE, b, k, out, sizeof out);
	m17l_port_feed(&rs_port, out, e);
	uint8_t drain[64];
	while (m17l_port_output(&rs_port, drain, sizeof drain) > 0) {}
}

static void rs_poll(void)
{
	if (!rs_init)
		return;
	m17l_port_poll(&rs_port);
#if CONFIG_M17LINK_ROLE_AUTO
	rs_env.busy = rs_busy || rs_rx;
	m17l_ar_poll(&rs_auto, &rs_role, &rs_port, &rs_env);
#endif
}

bool m17r_svc_status(m17l_gwstat_t *out)
{
	if (!rs_init)
		rs_start();
#if CONFIG_M17LINK_ROLE_AUTO
	rs_poll();
#endif
	m17_tnc_radio_t rs;
	m17l_role_radio_t rr;
	rs_radio(NULL, &rs);
	memset(&rr, 0, sizeof rr);
	rr.valid = rs.valid;
	rr.channel_busy = rs.channel_busy;
	rr.rx_active = rs.rx_active;
	rr.tx_inhibit = rs.inhibit;
	m17l_role_status(&rs_role, &rs_port, &rr, now_ms, out);
	if (!rs_gw)
		out->valid &= (uint8_t)~M17L_GWS_V_HOSTROLE;
	return true;
}

bool m17r_svc_set_role(uint8_t r)
{
	if (!rs_init)
		rs_start();
	if (!ui_svc_m17link_local())
		return false;
#if CONFIG_M17LINK_ROLE_AUTO
	return m17l_ar_policy(&rs_auto, &rs_role, &rs_port, &rs_env, r, M17L_ROLESRC_RADIO_KEY);
#else
	return m17l_role_set(&rs_role, &rs_port, r);
#endif
}

#if CONFIG_M17LINK_ROLE_AUTO
void m17r_svc_auto(m17r_auto_t *out)
{
	if (!rs_init)
		rs_start();
	*out = (m17r_auto_t){ .policy = rs_auto.policy, .why = rs_auto.why };
}
#endif

#if CONFIG_M17LINK_FP21
void m17r_svc_restore_role(uint8_t r)
{
	if (!rs_init)
		rs_start();
	if (r != M17L_DEVROLE_HANDHELD && r < M17L_DEVROLE_COUNT)
#if CONFIG_M17LINK_ROLE_AUTO
		(void)m17l_ar_policy(&rs_auto, &rs_role, &rs_port, &rs_env, m17r_kept_policy(r), M17L_ROLESRC_STORED);
#else
		(void)m17l_role_set(&rs_role, &rs_port, r);
#endif
}
#endif

#include "sim/m17l_gate_sim.c"

// returns true if the word was ours
static bool rs_token(const char *t, const char *arg)
{
#if CONFIG_M17LINK_CPS_GATE
	if (gate_token(t, arg))
		return true;
#endif
	if (!rs_init)
		rs_start();
	if (strcmp(t, "roles") == 0) { m17r_open_role(); return true; }
	if (strcmp(t, "gw") == 0) { m17r_open_status(); return true; }
#if CONFIG_M17LINK_ROLE_AUTO
	if (strcmp(t, "role") == 0 && arg != NULL) {
		(void)m17r_svc_set_role(strcmp(arg, "gateway") == 0 ? M17L_POLICY_GATEWAY : strcmp(arg, "alone") == 0 ? M17L_POLICY_STANDALONE : M17L_POLICY_AUTO);
		return true;
	}
	if (strcmp(t, "localptt") == 0) { rs_env.ptt_events++; rs_poll(); return true; }
	if (strcmp(t, "host") == 0 && arg != NULL && strcmp(arg, "attach") == 0) {
		uint8_t q[M17L_ATTACH_LEN] = { M17L_ATTACH_VERSION, M17L_ROLE_GATEWAY, 0, 0, 0, 0x2A, 0x3B, 0x4C, 0, 0, 0, M17L_HOSTCAP_REQUIRED };
		q[15] = (uint8_t)++rs_nonce;
		rs_ctl(M17L_OP_HOST_ATTACH, q, sizeof q);
		return true;
	}
#endif
	if (strcmp(t, "role") == 0 && arg != NULL) {
		(void)m17r_svc_set_role(strcmp(arg, "gateway") == 0 ? M17L_DEVROLE_GATEWAY : strcmp(arg, "pc") == 0 ? M17L_DEVROLE_PC : M17L_DEVROLE_HANDHELD);
		return true;
	}
	if (strcmp(t, "host") == 0 && arg != NULL) {
		if (strcmp(arg, "up") == 0) {
			uint8_t role = M17L_ROLE_GATEWAY;
			rs_ctl(M17L_OP_GET_INFO, &role, 1);
		} else if (strcmp(arg, "down") == 0) {
			now_ms += M17L_SESSION_MS + 1u;
			rs_poll();
		} else if (strcmp(arg, "ask") == 0 || strcmp(arg, "arm") == 0 || strcmp(arg, "keys") == 0) {
			rs_ctl(M17L_OP_TX_ARM_REQUEST, NULL, 0);
			rs_poll();
			if (strcmp(arg, "arm") == 0) {
				m17l_port_confirm(&rs_port, ui_svc_m17link_local());
				rs_poll();
			}
		} else if (strcmp(arg, "disarm") == 0) {
			rs_ctl(M17L_OP_TX_DISARM, NULL, 0);
			rs_poll();
		}
		return true;
	}
	if (strcmp(t, "heard") == 0 && arg != NULL) {
		uint8_t lsf[30];
		memset(lsf, 0, sizeof lsf);
		uint64_t src = rs_enc(arg);
		for (int i = 0; i < 6; i++) { lsf[i] = 0xFF; lsf[6 + i] = (uint8_t)(src >> (40 - 8 * i)); }
		m17l_port_rx_lsf(&rs_port, lsf);
		return true;
	}
	if (strcmp(t, "flood") == 0) {
		static const uint8_t z5[5], z16[16];
		for (int i = 0; i < 200; i++)
			m17l_port_rx_stream(&rs_port, 0, z5, (uint16_t)i, z16, 0, false);
		return true;
	}
	if (strcmp(t, "chan") == 0 && arg != NULL) {
		rs_chan_known = strcmp(arg, "unknown") != 0;
		rs_busy = strcmp(arg, "busy") == 0;
		rs_rx = strcmp(arg, "rx") == 0;
#if CONFIG_M17LINK_ROLE_AUTO
		rs_poll();
#endif
		return true;
	}
	if (strcmp(t, "inhibit") == 0 && arg != NULL) { rs_inhibit = strcmp(arg, "on") == 0; return true; }
	if (strcmp(t, "nogw") == 0) { rs_gw = false; rs_chan_known = false; return true; }
	return false;
}
#endif
