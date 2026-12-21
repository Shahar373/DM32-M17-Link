/* SPDX-License-Identifier: MIT */
/* One request of this service in the radio core's message slot, and what became of it (FP2, F-06).
 *
 * The slot is shared with the host link: each request has its own serial (64 bits, never reused), and the radio keeps
 * only its latest results. A host's request that ends between two looks can push ours out, so a result is ours only by
 * its serial, a later serial's result says that ours has ended, and nothing waits longer than M17L_SLOT_WAIT_MS.
 * Pure decisions, no state of the radio: m17l_rf_glue.c feeds it, tests/unit/test_m17l_fp2.c tests it. */
#ifndef M17L_SLOT_H
#define M17L_SLOT_H

#include <stdbool.h>
#include <stdint.h>

/* The radio core ends every request within its 5 s channel wait plus 2.5 s of transmission. Under the messenger's own
 * M17L_MSGR_RESULT_WAIT_MS, so every owner hears from here first */
#define M17L_SLOT_WAIT_MS 12000u

typedef struct {
    uint64_t serial;            /* the request the radio has for us, 0: none */
    uint32_t at_ms;             /* when it was handed over */
    uint32_t lost, timeouts;    /* requests whose result was not seen: another one replaced it, or none came */
} m17l_slot_t;

typedef enum {
    M17L_SLOT_WAIT = 0,         /* nothing to report */
    M17L_SLOT_DONE,             /* the radio's own verdict on our request */
    M17L_SLOT_UNKNOWN           /* it ended, or can no longer be on its way, and its verdict is not known */
} m17l_slot_ev_t;

/* A nonzero 32-bit token for a serial (the applications' tokens are 32 bits wide; 0 means refused) */
static inline uint32_t m17l_slot_token(uint64_t serial)
{
    uint32_t t = (uint32_t)serial;
    return serial == 0u ? 0u : t != 0u ? t : 0xFFFFFFFFu;
}

static inline uint32_t m17l_slot_taken(m17l_slot_t *s, uint64_t serial, uint32_t now_ms)
{
    s->serial = serial;
    s->at_ms = now_ms;
    return m17l_slot_token(serial);
}

/* ours: the radio still has the result of our serial. newest: the newest serial it has a result for. The slot serves
 * one request at a time and in order, so a newer one with a result means that ours ended before it */
static inline m17l_slot_ev_t m17l_slot_look(m17l_slot_t *s, bool ours, uint64_t newest, uint32_t now_ms, uint32_t *token)
{
    m17l_slot_ev_t ev;
    if (s->serial == 0u)
        return M17L_SLOT_WAIT;
    if (ours) {
        ev = M17L_SLOT_DONE;
    } else if (newest > s->serial) {
        ev = M17L_SLOT_UNKNOWN;
        s->lost++;
    } else if ((uint32_t)(now_ms - s->at_ms) >= M17L_SLOT_WAIT_MS) {
        ev = M17L_SLOT_UNKNOWN;
        s->timeouts++;
    } else {
        return M17L_SLOT_WAIT;
    }
    *token = m17l_slot_token(s->serial);
    s->serial = 0u;
    return ev;
}

#endif
