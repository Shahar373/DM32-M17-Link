/* SPDX-License-Identifier: MIT */
/*
 * RC2.3 Phase B: receive side of D1 positions and DT1 device telemetry (EXPERIMENTAL, CONFIG_M17LINK_RC23).
 *
 * One configured peer (the product topology: one field handheld and one vehicle Gateway), no station table. The
 * receiver claims only what is D1- or DT1-shaped: a VD LOCATION message with a 12-byte body, or VD type 9. Everything
 * else, Location v1 (11 bytes) and format B (16 bytes) included, goes on to the messenger exactly as before
 * (M17L_RTEL_PASS). It never sends anything: no ACK, no reply.
 *
 * Checks, in order: VD envelope and CRC (malformed / truncated), destination (the VD destination when F_DST, else the
 * LSF's: this station or broadcast, else NOT_FOR_US), source (the peer only: OTHER_SRC, NO_PEER), body (version,
 * malformed codes), duplicates (same id and CRC within 10 min), and for positions out-of-order fixes (OLDER). Only an
 * accepted report replaces the snapshot; nothing persists.
 *
 * With M17L_RC23_GWS1 the peer is a Gateway that numbers its reports (one VD id sequence, kept across its restarts):
 * an exact repeat of the report held is a DUP however late it comes, so it can never make old information look new;
 * a GWS1 with a lower id, or with an earlier boot epoch, is OLDER. After M17L_RTEL_GWS1_RESYNC_MS without an accepted
 * report the order is given up (a Gateway that lost its database starts again anywhere). Nothing here is authenticated:
 * the rules keep honest delays and repeats out, not a forger.
 *
 * Unknown fields stay unknown in the snapshot. A DT1 RSSI is about the station its tag names: rssi_ours is true only
 * when the tag is this station's, so an RSSI that belongs to another station is never shown as ours.
 */
#ifndef M17L_RTEL_H
#define M17L_RTEL_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "m17l_d1.h"
#include "m17l_dt1.h"

#ifndef M17L_RC23_GWS1
#define M17L_RC23_GWS1 0               /* RC2.3 C4: GWS1 Gateway status receive (profile m17link-rc23-c4 only) */
#endif
#if M17L_RC23_GWS1
#include "m17l_gws1.h"
#endif

#ifdef __cplusplus
extern "C" {
#endif

#define M17L_RTEL_BCAST 0xFFFFFFFFFFFFull
#define M17L_RTEL_DUP_MS 600000u           /* as the VD receiver's duplicate window */
#define M17L_RTEL_POS_STALE_S 120u         /* a position older than this (fix age) is shown as stale */
#define M17L_RTEL_DT1_STALE_S 900u         /* telemetry received longer ago than this is stale */
#define M17L_RTEL_ORDER_SLACK_S 2u         /* ages are whole seconds: a fix this much older still counts */
#define M17L_RTEL_UNKNOWN 0xFFFFFFFFu
#if M17L_RC23_GWS1
#define M17L_RTEL_GWS1_RESYNC_MS 900000u   /* no accepted GWS1 for this long: take any order (three stale limits) */
#define M17L_RTEL_ORDER_IDS 16u               /* D1/DT1: this many ids back is a delayed report, not a new start */
#define M17L_RTEL_FIXED_STALE_S 900u       /* a typed-in position (D1 fix "other") has no fix time: by reception age */
#endif

typedef enum {
    M17L_RTEL_PASS = 0,        /* not D1/DT1: the caller's existing path handles it (legacy behaviour) */
    M17L_RTEL_D1,              /* accepted, snapshot updated */
    M17L_RTEL_DT1,
    M17L_RTEL_DUP,
    M17L_RTEL_OLDER,           /* a position fix older than the one held */
    M17L_RTEL_NOT_FOR_US,
    M17L_RTEL_NO_PEER,         /* no peer configured: nothing is kept */
    M17L_RTEL_OTHER_SRC,
    M17L_RTEL_BAD_VERSION,
    M17L_RTEL_MALFORMED,       /* bad CRC, flags, codes or body length */
    M17L_RTEL_TRUNCATED,
#if M17L_RC23_GWS1
    M17L_RTEL_GWS1,            /* a Gateway status report accepted (directed to us, from the peer, flags 0) */
#endif
    M17L_RTEL_N
} m17l_rtel_res_t;

typedef struct {
    uint32_t n[M17L_RTEL_N];   /* per result; n[M17L_RTEL_PASS] counts Location v1 bodies passed on (legacy) */
} m17l_rtel_count_t;

typedef struct {
    uint64_t peer;
    bool have_d1, have_dt1;
    m17l_d1_rx_t d1;
    m17l_dt1_t dt1;
    uint32_t d1_rx_ms, dt1_rx_ms;
    uint16_t id[2], crc[2];
    uint32_t seen_ms[2];
    bool seen[2];
    m17l_rtel_count_t c;
#if M17L_RC23_GWS1
    bool have_gws1, gws1_restarted;
    m17l_gws1_t gws1;
    uint32_t gws1_rx_ms;
    uint16_t gws1_id, gws1_crc;
#endif
} m17l_rtel_t;

typedef struct {               /* a read-only copy for a screen or the debug link */
    uint64_t peer;
    bool have_d1;
    m17l_d1_rx_t d1;
    uint32_t d1_rx_age_s;      /* since it was received */
    uint32_t d1_fix_age_s;     /* rx age + the reported age; M17L_RTEL_UNKNOWN when the age was unknown or >= 62 s */
    bool d1_stale;             /* no fix, unknown fix age, or older than M17L_RTEL_POS_STALE_S */
    bool have_dt1;
    m17l_dt1_t dt1;
    uint32_t dt1_rx_age_s;
    bool dt1_stale;
    bool rssi_ours;            /* the DT1 RSSI is the peer's measurement of THIS station */
#if M17L_RC23_GWS1
    bool have_gws1;
    m17l_gws1_t gws1;
    uint32_t gws1_rx_age_s;    /* since it was received; show health only through m17l_gws1_view() */
    bool gws1_restarted;       /* the latest report's boot epoch differs from the one before it */
#endif
} m17l_rtel_snap_t;

void m17l_rtel_init(m17l_rtel_t *r);
/* A new peer (0: none) forgets what the old one reported; the counters stay. */
void m17l_rtel_set_peer(m17l_rtel_t *r, uint64_t peer);
/* One received M17 packet's data (VD). lsf_dst: the LSF destination; own: this station's address (0: unknown, then
 * only broadcast is for us). */
m17l_rtel_res_t m17l_rtel_rx(m17l_rtel_t *r, uint64_t src, uint64_t lsf_dst, uint64_t own, const uint8_t *data,
                             size_t len, uint32_t now_ms);
void m17l_rtel_snapshot(const m17l_rtel_t *r, uint64_t own, uint32_t now_ms, m17l_rtel_snap_t *out);

#ifdef __cplusplus
}
#endif

#endif
