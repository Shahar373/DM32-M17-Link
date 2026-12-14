/* SPDX-License-Identifier: MIT */
/*
 * M17Link voice messages: a store of Codec 2 frames kept as they arrived, for playing back later. Phase 11.8
 * prototype (docs/phase11/STANDALONE_VOICE_MESSAGES.md). Only the host unit tests and the simulator build it: no
 * firmware profile links it, and nothing here records or plays audio. It answers how much a voice message costs and
 * how a fixed store behaves when it fills.
 *
 * One fixed byte pool (no heap). A message is its station, its codec and its frames, back to back. Starting a message
 * when the pool or the table is full evicts the oldest finished one; a message that fills the pool while it is
 * recorded stops there and is marked cut. Frames are the codec's bits per M17 stream frame (40 ms):
 *   3200: 16 bytes (two 20 ms Codec 2 frames, stream type 2)
 *   1600: 8 bytes (one 40 ms Codec 2 frame; the other 8 bytes of a type 3 frame are data and are not kept)
 */
#ifndef M17L_VMSG_H
#define M17L_VMSG_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#ifndef M17L_VMSG_POOL
#define M17L_VMSG_POOL 6144u            /* bytes of codec frames (the prototype's size: 15 s of 3200) */
#endif
#ifndef M17L_VMSG_MAX
#define M17L_VMSG_MAX 8u                /* messages kept */
#endif
#if M17L_VMSG_POOL > 65535u
#error "M17L_VMSG_POOL: offsets are 16-bit"
#endif
#define M17L_VMSG_FRAME_MS 40u

typedef enum { M17L_VMSG_3200 = 0, M17L_VMSG_1600 = 1 } m17l_vmsg_codec_t;

#define M17L_VMSG_F_OPEN 0x01u          /* still being recorded */
#define M17L_VMSG_F_CUT 0x02u           /* the pool filled while it was recorded: its end is missing */
#define M17L_VMSG_F_UNHEARD 0x04u       /* not played back yet */

typedef struct {
    uint64_t peer;                      /* the sender (48-bit M17 address) */
    uint32_t at_ms;                     /* when it started */
    uint32_t id;                        /* stable, never 0 */
    uint16_t off;                       /* where its frames start in the pool */
    uint16_t frames;                    /* M17 frames kept (40 ms each) */
    uint8_t codec, flags;
} m17l_vmsg_t;

typedef struct {
    uint8_t pool[M17L_VMSG_POOL];
    m17l_vmsg_t msg[M17L_VMSG_MAX];     /* oldest first */
    uint8_t n;
    uint16_t used;                      /* bytes of the pool in use (messages are packed from 0) */
    uint32_t next_id;
    uint32_t evicted, cut;              /* counters, saturating */
} m17l_vmsg_store_t;

/* Bytes one 40 ms frame keeps for a codec, and the bytes a message of ms milliseconds needs */
unsigned m17l_vmsg_frame_bytes(m17l_vmsg_codec_t codec);
uint32_t m17l_vmsg_bytes_for(m17l_vmsg_codec_t codec, uint32_t ms);

void m17l_vmsg_init(m17l_vmsg_store_t *s);
/* Start a message (evicting the oldest finished ones if the table is full). 0: nothing can be started (a message is
   still open, or the codec is unknown) */
uint32_t m17l_vmsg_begin(m17l_vmsg_store_t *s, uint64_t peer, m17l_vmsg_codec_t codec, uint32_t now_ms);
/* Add one 40 ms frame (m17l_vmsg_frame_bytes(codec) bytes) to the open message. Evicts the oldest finished
   messages for room; with none left, the message is cut and false is returned (later frames are refused) */
bool m17l_vmsg_append(m17l_vmsg_store_t *s, uint32_t id, const uint8_t *frame);
/* The message is complete (end of stream, loss of signal) */
void m17l_vmsg_end(m17l_vmsg_store_t *s, uint32_t id);

unsigned m17l_vmsg_count(const m17l_vmsg_store_t *s);
const m17l_vmsg_t *m17l_vmsg_at(const m17l_vmsg_store_t *s, unsigned i);      /* 0: oldest */
const m17l_vmsg_t *m17l_vmsg_find(const m17l_vmsg_store_t *s, uint32_t id);
/* Frame k of a message, for playback (NULL past its end) */
const uint8_t *m17l_vmsg_frame(const m17l_vmsg_store_t *s, uint32_t id, unsigned k);
uint32_t m17l_vmsg_duration_ms(const m17l_vmsg_t *m);
uint32_t m17l_vmsg_size(const m17l_vmsg_t *m);
void m17l_vmsg_heard(m17l_vmsg_store_t *s, uint32_t id);
bool m17l_vmsg_delete(m17l_vmsg_store_t *s, uint32_t id);

#ifdef __cplusplus
}
#endif

#endif
