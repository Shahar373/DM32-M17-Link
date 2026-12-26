/* SPDX-License-Identifier: MIT */
/* Copyright (c) 2026 The DM32-M17-Link Authors */
/*
 * The automatic device role (FP3.1, docs/fp31/s3/ENABLING.md 2, docs/fp31/s3/ROLE.md), above m17link_role.
 *
 * The operator chooses a policy with the radio's keys: Automatic, Standalone, Gateway or PC / terminal. Under Automatic the
 * radio is a Gateway only while a computer proves itself: a session, the gateway role declared by GET_INFO, an attach with
 * this radio's callsign, the promises it must make, and a sign of life in the last 12 s. A cable proves nothing.
 *
 *  - Nothing here permits a transmission. Every change of role drops the permission (m17l_role_set), and so does a local PTT
 *    while a computer is attached. The operator's yes on the radio's keys is asked again.
 *  - Losing the evidence takes effect at once. Gaining the role waits for an idle radio.
 *  - An attach that was lost stays lost: the computer attaches again, with a new nonce.
 *  - A computer that never attaches is served as FP3 serves it.
 *
 * Pure C, no RTOS call. All of it runs in the host link task. Host-tested (tests/fp31_firmware/native/test_autorole.c).
 */
#ifndef M17LINK_AUTOROLE_H
#define M17LINK_AUTOROLE_H

#include "m17link_role.h"

#ifdef __cplusplus
extern "C" {
#endif

#if M17L_ROLE_AUTO

/* What the radio itself knows: the binding fills it for every poll */
typedef struct {
    bool ptt;                    /* the operator holds PTT now, as far as the radio can see the key */
    uint16_t ptt_events;         /* presses since power-up (wraps) */
    uint16_t starved;            /* the computer's transmissions that ended because its data stopped coming (wraps). The key and the data share a
                                  * wire and the radio reads no press while it transmits: this is all it sees of an operator who breaks in.
                                  * A pulled cable or a slow program looks the same and is treated the same */
    bool busy;                   /* receiving, transmitting, or a call is open: no moment to take a role */
} m17l_ar_env_t;

typedef struct {
    uint8_t policy, source;      /* M17L_POLICY_*, M17L_ROLESRC_* of the policy */
    bool attached, hold, deferred;
    uint8_t why, evidence;       /* M17L_ROLEWHY_*, M17L_REV_* as of the last poll */
    uint8_t attach_result;       /* M17L_ATTACH_* */
    uint8_t lost_why;            /* what ended the last attach */
    uint32_t nonce, last_nonce;
    uint64_t call;
    uint32_t generation;
    uint16_t breaks;
    uint16_t ptt_seen, ptt_count, losses, starved_seen;
    uint8_t rec[1 + M17L_ROLEREC_LEN];   /* the answer being sent */
} m17l_autorole_t;

void m17l_ar_init(m17l_autorole_t *a, const m17l_ar_env_t *env);
/* The operator's choice (source RADIO_KEY) or the stored one (STORED). False: not a policy. Takes effect at once */
bool m17l_ar_policy(m17l_autorole_t *a, m17l_role_t *r, m17l_port_t *port, const m17l_ar_env_t *env, uint8_t policy, uint8_t source);
/* After m17l_port_poll, every time */
void m17l_ar_poll(m17l_autorole_t *a, m17l_role_t *r, m17l_port_t *port, const m17l_ar_env_t *env);
/* ROLE_GET, HOST_ATTACH, HOST_DETACH with arguments of the right length (m17_tnc.c checks): the answer, its length */
size_t m17l_ar_op(m17l_autorole_t *a, m17l_role_t *r, m17l_port_t *port, const m17l_ar_env_t *env, uint8_t opcode,
                  const uint8_t *args, const uint8_t **out);
/* The operator pressed PTT, or broke into its transmission, since the computer attached: its transmissions are refused (M17_TNC_REFUSE_LOCAL_PTT) */
bool m17l_ar_hold(const m17l_autorole_t *a);

#endif /* M17L_ROLE_AUTO */

#ifdef __cplusplus
}
#endif
#endif
