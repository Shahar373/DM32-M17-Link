/* SPDX-License-Identifier: MIT */
/* Copyright (c) 2026 The DM32-M17-Link Authors */
/*
 * Device role (experimental, docs/post-rc1/DEVICE_ROLES.md): HANDHELD, GATEWAY or PC / TERMINAL, one firmware image.
 *
 * A role is a label with consequences for the SCREENS and the telemetry only. It never authorizes transmission: host
 * TX is still armed only by the operator through the existing question (m17l_port_confirm), and every existing gate
 * (TX inhibit, channel, TOT, Remote TX, the 30 s host timeout) applies unchanged in every role.
 *
 *  - HANDHELD is the default and the only value after a power-up. The role is volatile: there is no approved
 *    persistent storage for it in Preview, so it is never saved and never restored (an explicit gap, not a bug).
 *  - A change of role drops host TX rights (disarm), cancels a pending question and aborts a host stream in flight.
 *    It never arms anything, and no later event re-arms it.
 *
 * Pure C, no RTOS call. Host-tested (tests/unit/test_m17link_role.c).
 */
#ifndef M17LINK_ROLE_H
#define M17LINK_ROLE_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "m17link_port.h"

#ifdef __cplusplus
extern "C" {
#endif

#if M17L_ROLE

enum { M17L_DEVROLE_HANDHELD = 0, M17L_DEVROLE_GATEWAY = 1, M17L_DEVROLE_PC = 2, M17L_DEVROLE_COUNT };

typedef struct {
    uint8_t role;                /* M17L_DEVROLE_*; HANDHELD at init */
    uint32_t switches;           /* role changes since power-up */
    uint32_t rights_dropped;     /* changes that found host TX armed or asked, and dropped it */
    uint32_t streams_aborted;    /* changes that cut a host stream in flight */
} m17l_role_t;

void m17l_role_init(m17l_role_t *r);

/* Select a role (any task that owns the port: the binding calls it from the host link task). False: not a role.
 * Selecting the role already held changes nothing. Never arms, never transmits */
bool m17l_role_set(m17l_role_t *r, m17l_port_t *port, uint8_t role);

/* What the radio itself reports about its TX: the binding fills it from m17_tnc_radio_t (NULL: nothing reported) */
typedef struct {
    uint8_t valid;               /* M17_TNC_RS_* of the fields below */
    bool channel_busy, rx_active, tx_inhibit, on_air;
} m17l_role_radio_t;

/* The Gateway status screen's snapshot. A field counts only with its M17L_GWS_V_* bit: without it the screen says
 * UNKNOWN (never a default shown as a value) */
enum {
    M17L_GWS_V_SESSION = 1u << 0,    /* session, held, host_role, caps, auth */
    M17L_GWS_V_CHANNEL = 1u << 1,    /* channel_busy, rx_active */
    M17L_GWS_V_LAST_RX = 1u << 2,    /* last_rx_src, last_rx_age_ms */
    M17L_GWS_V_COUNTERS = 1u << 3,   /* rx_*, tx_*, error counters */
    M17L_GWS_V_INHIBIT = 1u << 4,    /* tx_inhibit */
    M17L_GWS_V_HOSTROLE = 1u << 5,
    M17L_GWS_V_HOSTTX = 1u << 7,     /* host_pkt_*: at least one host packet reached the TNC */
    M17L_GWS_V_RXACK = 1u << 8,      /* rxack_*: a receipt for this station was heard */
    M17L_GWS_V_OWNER = 1u << 6,      /* ack_owner, link, link_why, host_role_lost (a build with the gateway metadata) */   /* host_role: only a build with the gateway metadata (CONFIG_M17LINK_GW_META) knows it */
};
enum { M17L_AUTH_NONE, M17L_AUTH_ASKED, M17L_AUTH_ARMED, M17L_AUTH_INHIBITED, M17L_AUTH_NO_SESSION };

/* Who answers an addressed message with a receipt (RELIABLE_MESSAGING.md 8.4): exactly one of them, always */
enum { M17L_OWNER_RADIO = 0, M17L_OWNER_HOST = 1 };
/* The link as the Gateway screen shows it. Never inferred from the role alone: it needs a live session */
enum { M17L_LINK_DISCONNECTED = 0, M17L_LINK_CONNECTED = 1, M17L_LINK_DEGRADED = 2, M17L_LINK_HELD = 3 };
/* why DEGRADED (bit set): the role and the host's declared role disagree (the radio then follows the host's declaration for
 * receipts, so the screen says so), the radio's TX inhibit is on, a Gateway role without a channel report */
enum { M17L_LINKWHY_MISMATCH = 1, M17L_LINKWHY_INHIBIT = 2, M17L_LINKWHY_NO_CHANNEL = 4 };

typedef struct {
    uint16_t valid;              /* M17L_GWS_V_* */
    uint8_t role;
    bool session, held;          /* a host spoke KISS in the last 30 s / only a reception is being held for it */
    uint8_t host_role;           /* M17L_ROLE_* the host declared in GET_INFO (0 none) */
    uint32_t caps;               /* the capability word this build offers (M17L_CAP_*) */
    uint8_t auth;                /* M17L_AUTH_*: the current authorization state of host TX */
    bool channel_busy, rx_active, tx_inhibit;
    uint64_t last_rx_src;        /* base-40 source of the latest received LSF */
    uint32_t last_rx_age_ms;
    uint32_t rx_lsf, rx_packets, rx_stream_frames, tx_packets, tx_streams;
    uint32_t err_ring_drops, err_untrusted, err_tx_rejected, err_tx_refused, err_stream_aborts, err_protocol;
    uint32_t role_switches, rights_dropped;
    uint8_t ack_owner, link, link_why;
    /* the latest packet the host sent through the radio: counter, outcome (M17_TNC_RESULT_*), refusal (M17_TNC_REFUSE_*) and the
     * M17Link message it carried (0 type: not a VD message). PACKET_QUEUED means handed to the radio's TX pipeline, not aired */
    uint8_t host_pkt_id, host_pkt_result, host_pkt_refusal, host_pkt_vd_type;
    uint16_t host_pkt_vd_id;
    /* the latest receipt (VD ack) addressed to this station: which message it acknowledges, with what result, from whom */
    uint8_t rxack_result;
    uint16_t rxack_id;
    uint64_t rxack_src;
    uint32_t rxack_age_ms;
    uint32_t host_role_lost;     /* sessions that had declared the gateway role and ended (the radio took the receipts back) */
} m17l_gwstat_t;

void m17l_role_status(const m17l_role_t *r, const m17l_port_t *port, const m17l_role_radio_t *radio,
                      uint32_t now_ms, m17l_gwstat_t *out);

/* The device status record v1 on the wire (GET_DEVICE, GATEWAY_SESSION_V1.md 3): big endian, fixed length. A field whose
 * valid bit is clear is sent as zero and means "unknown"; the host reads the valid bits, never the zero */
#define M17L_GWREC_VERSION 1u
#define M17L_GWREC_CORE 69u       /* the first record: everything above this is additive within version 1 */
#define M17L_GWREC_OWNER 74u      /* core + the ownership block (ack_owner, link, link_why, host_role_lost) */
#define M17L_GWREC_LEN 93u        /* + the message identity block (the latest host packet, the latest receipt for this station) */
#define M17L_GWREC_AGE_UNKNOWN 0xFFFFFFFFu
size_t m17l_gwstat_encode(const m17l_gwstat_t *s, uint8_t *out, size_t cap);   /* 0: cap too small */
bool m17l_gwstat_decode(const uint8_t *in, size_t len, m17l_gwstat_t *s);      /* false: wrong version or length */

/* Text of a role for the screen and the logs */
const char *m17l_role_name(uint8_t role);

#endif /* M17L_ROLE */

#ifdef __cplusplus
}
#endif
#endif
