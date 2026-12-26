/* SPDX-License-Identifier: MIT */
/*
 * M17Link applications service (docs/architecture/STANDALONE_APPS.md): the messenger, the link tester, the voice+data
 * queue and (experimental) the band scope, owned by the UI task, with bounded hand-over rings for the two real-time
 * paths. Portable: the firmware binds it to RadioFoundry (m17link_apps/m17l_rf_glue.c), uiSim and the host tests to
 * fakes.
 *
 *   M17 receiver task --m17l_apps_rx_slot/_rx_packet--> SPSC rings (drop when full, counted) --poll (UI task)-->
 *       messenger, link tester
 *   UI task --messenger/link tester--> m17l_vd_tx_t queue --m17l_apps_tx_data (audio callback, O(1))--> 1600 data half
 *   UI task --messenger/link tester--> ops.send_packet --> the radio core's own M17 message slot and TX checks
 *
 * The real-time entry points never block, never wait for the UI task and do a bounded copy: voice is never delayed
 * for data. Nothing here keys the transmitter by itself except the link-test responder, which the operator turns on
 * explicitly for at most 10 minutes (m17l_lt.h), and, in images built with CONFIG_M17LINK_POSREP, automatic position
 * reports, which need both the operator's Location sharing and an Automatic position setting turned on with the
 * radio's own keys. Both are off at every power-up and never stored.
 */
#ifndef M17L_APPS_H
#define M17L_APPS_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "m17l_lt.h"
#include "m17l_msgr.h"
#include "m17l_vd.h"
#ifndef M17L_APPS_SCOPE
#define M17L_APPS_SCOPE 0
#endif
#if M17L_APPS_SCOPE
#include "m17l_scope.h"
#endif
#ifndef M17L_APPS_POSREP
#define M17L_APPS_POSREP 0
#endif
#if M17L_APPS_POSREP
#include "m17l_posrep.h"
#endif
#include "m17l_aplmin.h"           /* M17L_DATAONLY (default 0); the receiver itself only with it */
/* RC2.3 Phase B (CONFIG_M17LINK_RC23, docs/rc2-3/PHASE_B.md): D1 / DT1 reception from one peer and the reporting
 * policy in dry run on the radio's real inputs. EXPERIMENTAL; it sends nothing and stores nothing */
#ifndef M17L_RC23
#define M17L_RC23 0
#endif
#if M17L_RC23
#include "m17l_rdry.h"
#include "m17l_rsrc.h"
#include "m17l_rtel.h"
#endif
/* RC2.3 Phase C2 (CONFIG_M17LINK_RC23_TX, docs/rc2-3/PHASE_C2.md): the policy's reports go on air through the packet
 * slot, after the operator's confirmation. EXPERIMENTAL; without it the policy stays the Phase B dry run */
#ifndef M17L_RC23_TX
#define M17L_RC23_TX 0
#endif
#if M17L_RC23_TX
#if !M17L_RC23
#error "M17L_RC23_TX needs M17L_RC23"
#endif
#include "m17l_rtx.h"
#endif

#ifdef __cplusplus
extern "C" {
#endif

#define M17L_APPS_SLOT_RING 16u         /* 640 ms of 1600 frames */
#define M17L_APPS_PKT_RING 2u
/* one received packet: an SMS (text + NUL) up to the messenger's limit, at least a whole VD message */
#define M17L_APPS_PKT_MAX (M17L_MSGR_TEXT + 1u > 128u ? M17L_MSGR_TEXT + 1u : 128u)
#define M17L_APPS_STREAM_GAP_MS 400u    /* no slot for this long: the stream ended */

typedef struct {
    /* M17 packet through the radio core's message slot: a nonzero token, 0 when refused now */
    uint32_t (*send_packet)(void *ctx, uint64_t dst, uint8_t m17_type, const uint8_t *data, size_t len);
    /* The result of the last packet, once: true with *token and *sent when one completed since the last call */
    bool (*packet_result)(void *ctx, uint32_t *token, bool *sent);
    /* Why the last refused send_packet, or the last result packet_result gave with *sent false, failed (m17l_why_t,
     * Phase 12.2). May be NULL: the messenger then says only that the radio refused */
    uint8_t (*packet_why)(void *ctx);
    uint64_t (*own)(void *ctx);                 /* own M17 address on an M17 channel, 0 otherwise */
    uint32_t (*now_ms)(void *ctx);
    bool (*location)(void *ctx, m17l_vd_location_t *out);
    bool (*battery)(void *ctx, m17l_vd_battery_t *out);
    bool (*voice_tx_1600)(void *ctx);           /* the radio is in a 1600 voice transmission now */
    int16_t (*rssi)(void *ctx);                 /* the receiver's RSSI now, M17L_LT_NO_RSSI when unknown */
    void (*notify)(void *ctx, const m17l_msg_t *m);     /* a new message for the UI (toast), may be NULL */
    bool (*load)(void *ctx, uint8_t *img, size_t cap, size_t *len);    /* persistent store, may be NULL */
    bool (*save)(void *ctx, const uint8_t *img, size_t len);
    /* m17l_msgr_ops_t's context and seed: the channel a transmission would use now (0: none), and a random start for the
     * message ids. May be NULL */
    uint32_t (*context)(void *ctx);
    uint16_t (*seed)(void *ctx);
#if M17L_APPS_SCOPE
    m17l_scope_ops_t scope;
    bool (*scope_busy)(void *ctx);              /* TX, a call, scan or dual watch: the scope must not run */
#endif
#if M17L_APPS_POSREP
    /* The position now: valid, from the radio's own receiver (not typed in, not from a host or DMR) and when it was
     * taken, on now_ms's clock. False: no position at all */
    bool (*posrep_fix)(void *ctx, m17l_posrep_fix_t *out);
    /* The radio may start a transmission of its own now: an M17 channel, not receiving or transmitting, no TX
     * inhibit, the packet slot free. The radio core still makes all its own checks when the report is sent */
    bool (*posrep_tx_ok)(void *ctx);
    /* The radio's own battery level: M17L_POSREP_BAT_OK / _LOW (20 % or less) / _CRITICAL (10 % or less); may be NULL */
    uint8_t (*battery_level)(void *ctx);
#endif
#if M17L_RELIABLE
    /* A host that declared the gateway role is attached (m17l_port_host_role): it acknowledges what is addressed to
     * this station, so the radio does not. May be NULL */
    bool (*host_gateway)(void *ctx);
#if M17L_RCPT_OWNER
    /* Take back the receipt the radio core has under this token, if it is not on the air yet. May be NULL */
    void (*withdraw)(void *ctx, uint32_t token);
#endif
#endif
#if M17L_RC23
    /* RC2.3 dry run, once a second: the raw position and device values, read only (m17l_rsrc.h), and whether the
     * radio could start a transmission of its own now (radio_free). May be NULL: no inputs, no fix */
    void (*rc23_inputs)(void *ctx, m17l_rsrc_pos_t *pos, m17l_rsrc_dev_t *dev, bool *radio_free);
#endif
#if M17L_RC23_TX
    /* RC2.3 C2: this radio may send reports at all now: an M17 channel, not RX only, no TX inhibit, an own address.
     * NULL: never (reports stay unavailable). Whether it is free this second is rc23_inputs' radio_free */
    bool (*rc23_tx_able)(void *ctx);
#endif
    void *ctx;
} m17l_apps_ops_t;

#if M17L_APPS_POSREP
/* Automatic position reports: the operator's choices (indexes into these tables; 0 is Off) */
#define M17L_POSREP_EVERY_N 7u          /* Off, 15, 30, 60, 120, 300, 600 s */
#define M17L_POSREP_MOVE_N 6u           /* Off, 25, 50, 100, 250, 500 m */
#define M17L_POSREP_ACC_N 4u            /* accuracy limit: Off, 20, 50, 100 m */
#define M17L_POSREP_MIN_S 10u           /* never more often (the 15 s choice must work) */
#define M17L_POSREP_STALE_S 10u         /* never a fix older than this */
#define M17L_POSREP_CHECK_MS 1000u      /* how often the decision runs */
typedef struct {
    m17l_posrep_t r;
    uint8_t every, move, acc;           /* RAM only: Off at every power-up, never stored */
    uint8_t man;                        /* m17l_posrep_decision_t of the last manual request, for the UI */
    bool tx_prev;                       /* the radio could transmit at the previous check (channel debounce) */
    uint8_t last;                       /* m17l_posrep_decision_t of the last check */
    bool active;
    uint32_t tok;                       /* the report the radio has now, 0: none */
    uint32_t check_ms, hold_until_ms;
    /* the state before the report in flight: restored when the radio does not send it */
    bool undo_have;
    uint32_t undo_ms;
    int32_t undo_lat, undo_lon;
    uint32_t failed;
} m17l_apps_posrep_t;
#endif

typedef struct {
    uint64_t src, dst;
    uint8_t data[8];
    uint8_t lost;
} m17l_apps_slot_t;

typedef struct {
    uint64_t src, dst;
    uint8_t type, len;
    uint8_t data[M17L_APPS_PKT_MAX];
#if M17L_RC21
    int16_t rssi;                       /* the receiver's level as this packet was queued (struct padding: no RAM) */
#endif
} m17l_apps_pkt_t;

#if M17L_RC21
/* RC2.1 (docs/rc2-1/RECEPTION_METADATA.md): what this radio measured as one received message arrived. Kept in the
 * inbox entry's `tok`, which only sent entries use (the radio's packet token), so no RAM is added and the store format
 * is unchanged (tok is never saved). 0: nothing recorded for this message (a voice+data message, a host-injected one, a
 * message loaded after a restart). Never filled from a later or an earlier reception */
#define M17L_RXM_RF 0x80000000u         /* received over the air by this radio, as an M17 packet with a valid CRC */
#define M17L_RXM_RSSI 0x40000000u       /* the low 16 bits hold the signal level in dBm (int16) */
#define M17L_RXM_SMS 0x20000000u        /* an M17 SMS packet (type 5), not a VD packet */
#define M17L_RXM_HD 0x10000000u         /* an HD DATA object: both of its checks held; no M17 packet, no level of its own */
static inline uint32_t m17l_rxm_make(int16_t rssi, bool rssi_ok, bool sms)
{
    return M17L_RXM_RF | (rssi_ok ? M17L_RXM_RSSI | (uint16_t)rssi : 0u) | (sms ? M17L_RXM_SMS : 0u);
}
static inline int16_t m17l_rxm_rssi(uint32_t m) { return (int16_t)(uint16_t)(m & 0xFFFFu); }
/* A delivered sent entry's acknowledgement latency, in `tok` as ms + 1 (0: not measured); see m17l_msgr.c */
static inline bool m17l_txm_latency(const m17l_msg_t *e, uint32_t *ms)
{
    if (e->state != M17L_MSG_DELIVERED || e->tok == 0u)
        return false;
    *ms = e->tok - 1u;
    return true;
}
#endif

typedef struct {
    uint32_t slots_in, slots_dropped, pkts_in, pkts_dropped, pkts_too_long;   /* too long: an SMS is kept cut */
    uint32_t tx_data_calls, tx_data_filled, tx_restarts;
    uint32_t saves, save_fail, loads;
    /* high-water marks (the deepest each queue has been): runtime instrumentation for the resource audit */
    uint8_t slot_hwm, pkt_hwm, txq_hwm;
} m17l_apps_counts_t;

#ifndef M17L_DATAONLY_PARTIAL_TTL_MS
#define M17L_DATAONLY_PARTIAL_TTL_MS 120000u   /* a stalled partial message is dropped after this long (APP_LAYER.md: 600 s) */
#endif
#if M17L_DATAONLY
/* The DATA ONLY application layer's receiver (docs/post-rc1/APL_FIRMWARE_POLICY.md): one message reassembled at a time,
 * one acknowledgement waiting for the radio. RAM only; nothing is stored, nothing is resent after a restart */
typedef struct {
    aplm_rx_t rx;
    uint8_t ack[APLM_ACK_MAX];
    uint8_t ack_len;                    /* 0: no acknowledgement waiting */
#if M17L_RCPT_OWNER
    uint32_t ack_ms;                    /* the packet it answers came */
#endif
    uint64_t ack_dst;
    uint32_t tok;                       /* the acknowledgement the radio has now, 0: none */
    uint32_t packets, delivered, acks_sent, acks_dropped, ack_failed, host_owned;
    uint32_t not_for_us;                /* addressed to another station or to everyone, or no own address: no answer */
    uint32_t receipts_off;              /* an answer was due, but the operator's receipts are off */
    uint64_t from;                      /* the sender of the packet being handled */
} m17l_apps_dataonly_t;
#endif

typedef struct {
    m17l_msgr_t msgr;
    m17l_lt_t lt;
#if M17L_DATAONLY
    m17l_apps_dataonly_t dataonly;
#endif
    m17l_vd_tx_t vtx;
#if M17L_APPS_SCOPE
    m17l_scope_t scope;
#endif
#if M17L_APPS_POSREP
    m17l_apps_posrep_t pr;
#endif
#if M17L_RC23
    struct {
        m17l_rdry_t dry;                /* policy in dry run: never commits, never sends */
        m17l_rtel_t rx;                 /* the peer's latest D1 / DT1 */
        m17l_rsrc_up_t up;              /* uptime across the 49.7-day wrap */
#if M17L_RC23_TX
        m17l_rtx_t tx;                  /* the transmit stage: disarmed after every start */
#endif
        uint32_t uptime_s, next_ms;
        bool started;
    } rc23;
#endif
    m17l_apps_ops_t ops;
    /* receiver task -> UI task */
    m17l_apps_slot_t slot_ring[M17L_APPS_SLOT_RING];
    volatile uint8_t slot_head, slot_tail;
    m17l_apps_pkt_t pkt_ring[M17L_APPS_PKT_RING];
    volatile uint8_t pkt_head, pkt_tail;
    /* audio callback */
    uint32_t tx_last_ms;
    /* UI task */
    bool in_voice_tx, stream_open;
    uint64_t stream_src;
    uint32_t last_slot_ms;
    uint32_t cx;                        /* the radio context at the last poll (ops.context) */
    bool dirty;
    uint32_t dirty_ms;
    m17l_apps_counts_t c;
} m17l_apps_t;

void m17l_apps_init(m17l_apps_t *a, const m17l_apps_ops_t *ops);

/* M17 receiver task: one 1600 voice+data stream frame's data half (NULL: the frame was lost) */
void m17l_apps_rx_slot(m17l_apps_t *a, uint64_t src, uint64_t dst, const uint8_t *data8);
/* M17 receiver task: a packet that passed its CRC (type, then data with any SMS NUL; no CRC) */
void m17l_apps_rx_packet(m17l_apps_t *a, uint64_t src, uint64_t dst, uint8_t type, const uint8_t *data, size_t len);
/* Audio callback, each 1600 TX frame: the 8 data bytes. True when filled (else zeros) */
bool m17l_apps_tx_data(m17l_apps_t *a, uint8_t out[8], uint32_t now_ms);

/* UI task, every tick */
#if M17L_HD_TX
/* This radio's position (kind 2, a D1 record) or telemetry (kind 3, a DT1 record) as an HD DATA object, the inputs and the
 * checks of RC2.3's reports. 0: no fix of the radio's own receiver, or nothing to say */
size_t m17l_apps_hd_report(m17l_apps_t *a, uint8_t kind, uint8_t out[M17L_HD_ENVELOPE + 16u]);
#endif
#if M17L_HD
/* FP3 laboratory (docs/fp3/HD_LAB.md): one received and checked HD DATA object, envelope included, addressed to this
 * station; UI task. Text goes to the messenger's inbox, a position and a DT1 record through the paths their M17 packets
 * take, so one rule decides what is shown. True: taken. Nothing is answered or confirmed */
bool m17l_apps_rx_hd(m17l_apps_t *a, uint64_t src, const uint8_t *obj, size_t n);
#endif
void m17l_apps_poll(m17l_apps_t *a);
/* Persist now if there are unsaved changes (power-off hook) */
void m17l_apps_flush(m17l_apps_t *a);

#if M17L_RC23
/* RC2.3: read-only views (UI task). The peer is RAM only and 0 (none) after every start; the configuration is the
 * policy's (sharing OFF after every start). m17l_apps_rc23_set_cfg: a checked configuration, its gateway as the peer */
const m17l_rdry_t *m17l_apps_rc23_dry(const m17l_apps_t *a);
const m17l_rtel_t *m17l_apps_rc23_rx(const m17l_apps_t *a);
int m17l_apps_rc23_set_cfg(m17l_apps_t *a, const m17l_rcfg_t *cfg);
#endif
#if M17L_RC23_TX
/* The operator confirmed sharing to the configured destination (true), or stopped it (false: sharing OFF too) */
void m17l_apps_rc23_arm(m17l_apps_t *a, bool on);
const m17l_rtx_t *m17l_apps_rc23_tx(const m17l_apps_t *a);
#endif

/* Station addresses (M17 base-40): text <-> 48-bit. "ALL" / "@ALL" is broadcast */
bool m17l_addr_parse(const char *text, uint64_t *addr);
void m17l_addr_text(uint64_t addr, char out[12]);
/* UTF-8 -> the handset's ISO-8859-1 display text ('?' for what it cannot show) */
size_t m17l_utf8_to_display(const char *utf8, char *out, size_t cap);

/* Status lines (key=value, "-" when unavailable) for the debug link and HTTP: apps.* and lt.* */
#if M17L_APPS_POSREP
/* Automatic position reports (UI task). every and move index the tables above; out-of-range reads Off. Reports go out
 * only while Location sharing is also on. Turning both off, or sharing off, forgets the last report */
void m17l_apps_posrep_set(m17l_apps_t *a, uint8_t every, uint8_t move);
void m17l_apps_posrep_set_acc(m17l_apps_t *a, uint8_t acc);
uint16_t m17l_apps_posrep_acc_m(uint8_t acc);
/* "Send my location now": needs sharing on, a receiver fix, a free channel. Returns the decision: SEND_MANUAL when the
 * report went to the radio, else why not (DISABLED when sharing is off). Never sends typed coordinates */
uint8_t m17l_apps_posrep_manual(m17l_apps_t *a);
/* Location sharing is on (a manual or automatic report may go out): for the on-screen indicator. With M17L_RC23_TX
 * there is one sharing state, the RC2.3 one: on means confirmed, for its destination only. The older switch and its
 * automatic reports do not exist there (kept off on every poll), and a manual report goes to the same destination */
bool m17l_apps_posrep_sharing(const m17l_apps_t *a);
uint16_t m17l_apps_posrep_every_s(uint8_t every);
uint16_t m17l_apps_posrep_move_m(uint8_t move);
const char *m17l_apps_posrep_name(uint8_t decision);
#endif

typedef void (*m17l_kv_fn)(void *ctx, const char *key, const char *value);
void m17l_apps_view(const m17l_apps_t *a, m17l_kv_fn kv, void *ctx);
#if M17L_RC23
/* rc23.*: the dry run and the receiver, read only; the debug link's m17link view calls it (not the Health screen) */
void m17l_apps_rc23_view(const m17l_apps_t *a, m17l_kv_fn kv, void *ctx);
#endif

#ifdef __cplusplus
}
#endif
#endif
