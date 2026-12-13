/* SPDX-License-Identifier: MIT */
/* Quick reply synchronization exchange (m17l_qsync.h). The lock guards only q->state and the small fields; the
 * task that moved the state to HOST_READ, HOST_WRITE or BUILD owns buf until it moves the state on */
#include "m17l_qsync.h"

#include <string.h>

static void lock(m17l_qsync_t *q) { if (q->ops.lock) q->ops.lock(q->ops.ctx); }
static void unlock(m17l_qsync_t *q) { if (q->ops.unlock) q->ops.unlock(q->ops.ctx); }

void m17l_qsync_init(m17l_qsync_t *q, const m17l_qsync_ops_t *ops)
{
    memset(q, 0, sizeof *q);
    if (ops != NULL)
        q->ops = *ops;
    q->state = M17L_QSYNC_EMPTY;
    q->set_status = M17L_QSYNC_STATUS_NONE;
}

size_t m17l_qsync_get(m17l_qsync_t *q, uint8_t *out, size_t cap)
{
    if (cap < M17L_QSYNC_HDR)
        return 0;
    lock(q);
    uint8_t st = q->state;
    out[0] = M17L_QSYNC_VERSION;
    out[1] = st == M17L_QSYNC_SNAPSHOT ? 0 : st == M17L_QSYNC_EMPTY ? M17L_QSYNC_F_NO_SNAPSHOT : M17L_QSYNC_F_PENDING;
    out[2] = q->set_seq;
    out[3] = q->set_status;             /* F_PERSISTENT is never set: the messenger's list is RAM only */
    size_t len = q->len;
    if (st != M17L_QSYNC_SNAPSHOT || cap < M17L_QSYNC_HDR + len) {
        unlock(q);
        return st == M17L_QSYNC_SNAPSHOT ? 0 : M17L_QSYNC_HDR;
    }
    q->state = M17L_QSYNC_HOST_READ;
    unlock(q);
    memcpy(out + M17L_QSYNC_HDR, q->buf, len);
    lock(q);
    q->state = M17L_QSYNC_SNAPSHOT;
    unlock(q);
    return M17L_QSYNC_HDR + len;
}

m17l_quick_status_t m17l_qsync_set(m17l_qsync_t *q, const uint8_t *rec, size_t len, uint8_t *seq, bool *busy)
{
    *busy = false;
    /* the whole check first: m17l_quick_check reads only the record and this build's limits */
    m17l_quick_status_t st = m17l_quick_check(rec, len);
    if (st != M17L_QUICK_OK)
        return st;
    if (len > sizeof q->buf)
        return M17L_QUICK_E_FORMAT;
    lock(q);
    if (q->state != M17L_QSYNC_SNAPSHOT && q->state != M17L_QSYNC_EMPTY) {
        unlock(q);
        *busy = true;                   /* an earlier SET not yet applied, or the UI task is encoding */
        return M17L_QUICK_OK;
    }
    q->state = M17L_QSYNC_HOST_WRITE;
    unlock(q);
    memcpy(q->buf, rec, len);
    lock(q);
    q->len = (uint16_t)len;
    *seq = ++q->set_seq;
    q->state = M17L_QSYNC_PENDING;
    unlock(q);
    return M17L_QUICK_OK;
}

void m17l_qsync_service(m17l_qsync_t *q, m17l_msgr_t *m)
{
    lock(q);
    uint8_t st = q->state;
    bool apply = st == M17L_QSYNC_PENDING;
    bool stale = st == M17L_QSYNC_EMPTY || (st == M17L_QSYNC_SNAPSHOT && (!q->fresh || q->snap_gen != m->quick_gen));
    if (!apply && !stale) {
        unlock(q);                      /* nothing to do, or the host task holds the slot: next tick */
        return;
    }
    q->state = M17L_QSYNC_BUILD;
    unlock(q);
    uint8_t result = q->set_status;
    if (apply)                          /* checked when it came in; apply checks again and writes whole or not at all */
        result = (uint8_t)m17l_quick_apply(m, q->buf, q->len);
    size_t n = m17l_quick_encode(m, q->buf, sizeof q->buf);
    lock(q);
    q->set_status = result;
    q->len = (uint16_t)n;
    q->snap_gen = m->quick_gen;
    q->fresh = true;
    q->state = n > 0 ? M17L_QSYNC_SNAPSHOT : M17L_QSYNC_EMPTY;
    unlock(q);
}
