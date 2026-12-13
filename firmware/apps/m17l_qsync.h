/* SPDX-License-Identifier: MIT */
/*
 * Quick reply synchronization over the host link (Phase 9, QR_GET / QR_SET; docs/architecture/QUICK_REPLY_BACKEND.md
 * section 5). The TNC runs in the host task and the messenger in the UI task, so the record crosses tasks through this
 * one-slot exchange and nothing in the host task writes the messenger:
 *
 *   host task  m17l_qsync_set: check the whole record (m17l_quick_check, a pure function), copy it in, mark it pending
 *   UI task    m17l_qsync_service: apply it (m17l_quick_apply: whole or nothing), then encode the messenger's list
 *              back into the slot as the snapshot GET reads (also after any local edit on the radio)
 *   host task  m17l_qsync_get: the snapshot, with the last SET's sequence number and applied status
 *
 * The slot holds one record (216 B, 608 B with the long store). The binding's lock (a critical section on the radio)
 * covers only the state changes: a task first takes the slot by its state (HOST_READ, HOST_WRITE, BUILD), copies or
 * encodes with the lock released, then hands the slot on. The other task never touches the bytes meanwhile, so no
 * copy, encode or CRC runs with interrupts masked.
 * Volatile: the messenger keeps its list in RAM, so a SET lasts until power-off (flag M17L_QSYNC_F_PERSISTENT is 0).
 * Nothing is written to flash.
 */
#ifndef M17L_QSYNC_H
#define M17L_QSYNC_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "m17l_msgr.h"
#include "m17l_quick.h"

#ifdef __cplusplus
extern "C" {
#endif

#define M17L_QSYNC_VERSION 1u
#define M17L_QSYNC_HDR 4u               /* GET answer: version, flags, set_seq, set_status, then the record */
#define M17L_QSYNC_F_PERSISTENT 0x01u   /* the list survives a power cycle (0 on every image today: RAM only) */
#define M17L_QSYNC_F_PENDING 0x02u      /* a SET waits for the UI task: no record in this answer, ask again */
#define M17L_QSYNC_F_NO_SNAPSHOT 0x04u  /* the messenger has not started yet: no record, ask again */
#define M17L_QSYNC_STATUS_NONE 0xFFu    /* set_status before the first SET */

typedef enum {
    M17L_QSYNC_EMPTY = 0,       /* no snapshot yet (the UI task has not run) */
    M17L_QSYNC_SNAPSHOT,        /* buf: the list as the UI task last encoded it */
    M17L_QSYNC_HOST_READ,       /* the host task copies the snapshot out */
    M17L_QSYNC_HOST_WRITE,      /* the host task copies a checked record in */
    M17L_QSYNC_PENDING,         /* buf: a SET for the UI task to apply */
    M17L_QSYNC_BUILD            /* the UI task applies or encodes */
} m17l_qsync_state_t;

typedef struct {
    void (*lock)(void *ctx);
    void (*unlock)(void *ctx);
    void *ctx;
} m17l_qsync_ops_t;

typedef struct {
    m17l_qsync_ops_t ops;
    uint8_t state;                  /* m17l_qsync_state_t */
    uint8_t set_seq;                /* moves with each SET accepted for applying (wraps) */
    uint8_t set_status;             /* m17l_quick_status_t of the latest applied SET, M17L_QSYNC_STATUS_NONE none */
    uint8_t snap_gen;               /* the messenger's quick_gen the snapshot was made from */
    bool fresh;                     /* snap_gen is valid */
    uint16_t len;
    uint8_t buf[M17L_QUICK_REC_MAX];
} m17l_qsync_t;

void m17l_qsync_init(m17l_qsync_t *q, const m17l_qsync_ops_t *ops);

/* Host task. The GET answer (version, flags, set_seq, set_status, record) into out; returns its length, 0 if cap is
 * too small. With F_PENDING or F_NO_SNAPSHOT the answer is the 4-byte header alone */
size_t m17l_qsync_get(m17l_qsync_t *q, uint8_t *out, size_t cap);

/* Host task. M17L_QUICK_OK: accepted and queued as *seq (applied on the UI task's next tick). Any other status:
 * refused whole, nothing queued, the list unchanged. *busy: a previous SET is still pending (nothing queued) */
m17l_quick_status_t m17l_qsync_set(m17l_qsync_t *q, const uint8_t *rec, size_t len, uint8_t *seq, bool *busy);

/* UI task, every tick: apply a pending SET; refresh the snapshot when the list changed */
void m17l_qsync_service(m17l_qsync_t *q, m17l_msgr_t *m);

#ifdef __cplusplus
}
#endif

#endif /* M17L_QSYNC_H */
