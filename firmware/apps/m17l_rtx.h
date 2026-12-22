/* SPDX-License-Identifier: MIT */
/*
 * RC2.3 Phase C2: the transmit stage for D1 / v1 positions and DT1 telemetry (EXPERIMENTAL, CONFIG_M17LINK_RC23_TX).
 *
 * It sits between the reporting policy (m17l_rpol, Phases A/B) and the radio's existing packet slot (the apps
 * service's send_packet / packet_result, the same path, TX guard and channel checks as messages and the legacy
 * position report). It is not a scheduler: once a second it runs the policy check, and when a report is recommended,
 * the operator has armed sharing for exactly that destination and the radio is free, it builds the report from the
 * values of that moment and hands it to the slot. One report at a time.
 *
 * Accounting: an allowance is used only when the radio reports the packet as SENT (RADIO_M17_MSG_TX_SENT: the
 * transmitter keyed and the modem drained). A refusal (slot busy, channel busy, TX guard, no M17 channel) or a failed
 * transmission cancels the recommendation and uses nothing. A report that cannot go now is never kept: the next
 * recommendation is built from the fix of that moment, so an obsolete position is never sent late.
 *
 * Opt-in: nothing is sent unless m17l_rtx_arm() was called for the destination the configuration implies (the
 * operator's confirmation on the radio). Any change of destination, and sharing OFF, disarms. RAM only: after every
 * start the stage is disarmed and the configuration is OFF.
 *
 * Packets (docs/rc2-2/RC23_FIRMWARE_HANDOFF.md): a VD envelope without M17L_VD_F_DST in an M17 packet of type 0x00,
 * the LSF destination being the Gateway (directed) or broadcast. Broadcast positions are always v1 (legacy radios
 * decode them); directed positions follow the configured format (v1 or D1); DT1 is VD type 9.
 */
#ifndef M17L_RTX_H
#define M17L_RTX_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "m17l_rdry.h"
#include "m17l_rsrc.h"
#include "m17l_vd.h"

#ifndef M17L_RTX_DIAG
#define M17L_RTX_DIAG 0          /* FP2.1 images: what became of the latest report */
#endif

#ifdef __cplusplus
extern "C" {
#endif

#ifndef M17L_RC23_TX
#define M17L_RC23_TX 0
#endif

typedef enum {
    M17L_RTX_OFF = 0,          /* sharing Off */
    M17L_RTX_CONFIRM,          /* a destination is configured but the operator has not confirmed it: nothing is sent */
    M17L_RTX_UNAVAILABLE,      /* this radio cannot send reports now: no M17 channel, RX only, TX inhibit, no address */
    M17L_RTX_SENDING,          /* a report is in the radio's slot */
    M17L_RTX_WAIT_GPS,         /* no fresh fix from the radio's own receiver */
    M17L_RTX_DEFER_BUSY,       /* channel, call, message or acknowledgement first */
    M17L_RTX_DEFER_BUDGET,     /* the position budget is used up for now */
    M17L_RTX_BATTERY,          /* critical battery: no automatic reports */
    M17L_RTX_ON,               /* armed and waiting for the next interval or event */
} m17l_rtx_state_t;

typedef struct {
    uint32_t recs[2];          /* recommendations acted on: [M17L_RPOL_POS], [M17L_RPOL_TEL] */
    uint32_t handed[2];        /* taken by the radio's slot */
    uint32_t sent[2];          /* reported SENT by the radio (the only ones that use an allowance) */
    uint32_t failed[2];        /* taken, then not sent (busy channel, guard, context) */
    uint32_t refused[2];       /* not taken by the slot */
    uint32_t not_armed;        /* recommended while sharing was not confirmed: cancelled */
    uint32_t no_data;          /* recommended but no valid data to build from (never invented): cancelled */
    uint32_t deferred_busy, deferred_budget, waited_gps;   /* checks held for that reason */
    uint32_t sent_after_change;    /* sent by the radio after a configuration change (the slot cannot be recalled) */
    uint32_t acct_errors;      /* an allowance the policy refused for a report that was sent (must stay 0) */
} m17l_rtx_counts_t;

typedef struct {
    uint64_t armed_dst;        /* the destination the operator confirmed, 0: disarmed */
    uint32_t tok;              /* the report in the radio's slot, 0: none */
    uint8_t kind;              /* its m17l_rpol_kind_t */
    uint64_t tok_dst;
    uint8_t tok_fmt;           /* m17l_locfmt_t of a position in the slot */
    bool free_prev;            /* the radio was free at the previous check (a call starting is not interrupted) */
    uint8_t state;             /* m17l_rtx_state_t */
    bool have_ok[2];
    uint32_t ok_ms[2];         /* the last report the radio sent, per kind */
    uint64_t ok_dst[2];
    uint8_t ok_fmt;            /* m17l_locfmt_t of the last position sent */
    m17l_rtx_counts_t c;
#if M17L_RTX_DIAG
    /* FP2.1: the latest report handed to the radio, or refused by it, for the diagnostics screen. Sent means the
     * radio put it on air, never that any station received it. */
    uint8_t try_res;           /* M17L_RTX_TRY_* */
    uint8_t try_kind;          /* m17l_rpol_kind_t */
    uint8_t try_fmt;           /* m17l_locfmt_t of a position */
    uint32_t try_ms;
#endif
} m17l_rtx_t;

enum { M17L_RTX_TRY_NONE, M17L_RTX_TRY_WAITING, M17L_RTX_TRY_SENT, M17L_RTX_TRY_NOT_SENT };

typedef struct {
    /* the radio's packet slot: an M17 packet of type 0x00 to dst; a nonzero token, 0 when refused now */
    uint32_t (*send)(void *ctx, uint64_t dst, const uint8_t *data, size_t len);
    void *ctx;
    uint16_t *wire_id;         /* the VD id counter shared with the messenger; used up only when the slot takes it */
    uint16_t caps;             /* M17L_DT1_CAP_* this radio announces */
} m17l_rtx_ops_t;

void m17l_rtx_init(m17l_rtx_t *t);
/* The operator confirmed sending to dst (the configuration's m17l_rcfg_dst); 0 disarms. */
void m17l_rtx_arm(m17l_rtx_t *t, uint64_t dst);
/* Once a second: the policy check on in (busy: channel or radio not free, a call, message or acknowledgement pending),
 * then at most one report handed to the slot. able: this radio can send reports at all now (see UNAVAILABLE). */
void m17l_rtx_step(m17l_rtx_t *t, m17l_rdry_t *d, const m17l_rpol_in_t *in, bool able, const m17l_rsrc_pos_t *pos,
                   const m17l_rsrc_dev_t *dev, uint32_t uptime_s, const m17l_rtx_ops_t *ops);
/* The radio's verdict on the token: true when this stage owns it (and has taken the result). */
bool m17l_rtx_result(m17l_rtx_t *t, m17l_rdry_t *d, uint32_t tok, bool sent, uint32_t now_ms);
/* One report as it goes on air (VD envelope, no F_DST): 0 when the data does not allow it (no own fix: never invented).
 * kind m17l_rpol_kind_t (POS or TEL), fmt m17l_locfmt_t for POS. */
size_t m17l_rtx_build(uint8_t kind, uint8_t fmt, uint16_t id, const m17l_rsrc_pos_t *pos, const m17l_rsrc_dev_t *dev,
                      uint16_t caps, uint32_t uptime_s, uint32_t now_ms, uint8_t out[M17L_VD_MSG_MAX]);
/* The position format for a destination: broadcast is always v1 (legacy radios), directed follows the setting. */
uint8_t m17l_rtx_fmt(uint64_t dst, uint8_t configured);

#ifdef __cplusplus
}
#endif

#endif
