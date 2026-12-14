/* SPDX-License-Identifier: MIT */
/* M17Link voice messages (m17l_vmsg.h): Phase 11.8 prototype, host and simulator only. The firmware build compiles
   every file of m17link_apps/; without M17L_VMSG_PROTOTYPE (set only by the unit test and the simulator) this file
   is empty, and build_profiles.sh checks that no m17l_vmsg_ symbol reached an image */
#if defined(M17L_VMSG_PROTOTYPE)
#include "m17l_vmsg.h"

#include <string.h>

unsigned m17l_vmsg_frame_bytes(m17l_vmsg_codec_t codec)
{
    return codec == M17L_VMSG_3200 ? 16u : codec == M17L_VMSG_1600 ? 8u : 0u;
}

uint32_t m17l_vmsg_bytes_for(m17l_vmsg_codec_t codec, uint32_t ms)
{
    uint32_t frames = (ms + M17L_VMSG_FRAME_MS - 1u) / M17L_VMSG_FRAME_MS;
    return frames * m17l_vmsg_frame_bytes(codec);
}

void m17l_vmsg_init(m17l_vmsg_store_t *s)
{
    memset(s, 0, sizeof *s);
    s->next_id = 1;
}

static void sat32(uint32_t *v)
{
    if (*v != 0xFFFFFFFFu)
        (*v)++;
}

static m17l_vmsg_t *open_msg(m17l_vmsg_store_t *s)
{
    return s->n > 0 && (s->msg[s->n - 1u].flags & M17L_VMSG_F_OPEN) ? &s->msg[s->n - 1u] : NULL;
}

/* Remove message i and pack the pool: the messages after it move down by its size */
static void drop(m17l_vmsg_store_t *s, unsigned i)
{
    uint32_t size = m17l_vmsg_size(&s->msg[i]);
    uint16_t off = s->msg[i].off;
    memmove(&s->pool[off], &s->pool[off + size], s->used - off - size);
    s->used = (uint16_t)(s->used - size);
    for (unsigned j = i + 1u; j < s->n; j++)
        s->msg[j].off = (uint16_t)(s->msg[j].off - size);
    memmove(&s->msg[i], &s->msg[i + 1u], sizeof s->msg[0] * (s->n - i - 1u));
    s->n--;
}

/* Evict the oldest finished message; false when there is none (only the open one is left) */
static bool evict_oldest(m17l_vmsg_store_t *s)
{
    for (unsigned i = 0; i < s->n; i++) {
        if (!(s->msg[i].flags & M17L_VMSG_F_OPEN)) {
            drop(s, i);
            sat32(&s->evicted);
            return true;
        }
    }
    return false;
}

uint32_t m17l_vmsg_begin(m17l_vmsg_store_t *s, uint64_t peer, m17l_vmsg_codec_t codec, uint32_t now_ms)
{
    if (open_msg(s) != NULL || m17l_vmsg_frame_bytes(codec) == 0)
        return 0;
    while (s->n >= M17L_VMSG_MAX)
        (void)evict_oldest(s);
    m17l_vmsg_t *m = &s->msg[s->n++];
    memset(m, 0, sizeof *m);
    m->peer = peer;
    m->at_ms = now_ms;
    if (s->next_id == 0)
        s->next_id = 1;                 /* a zeroed store (static) works without m17l_vmsg_init */
    m->id = s->next_id++;
    m->off = s->used;
    m->codec = (uint8_t)codec;
    m->flags = M17L_VMSG_F_OPEN | M17L_VMSG_F_UNHEARD;
    return m->id;
}

bool m17l_vmsg_append(m17l_vmsg_store_t *s, uint32_t id, const uint8_t *frame)
{
    m17l_vmsg_t *m = open_msg(s);
    if (m == NULL || m->id != id || (m->flags & M17L_VMSG_F_CUT))
        return false;
    unsigned fb = m17l_vmsg_frame_bytes((m17l_vmsg_codec_t)m->codec);
    while (s->used + fb > M17L_VMSG_POOL) {
        if (!evict_oldest(s)) {
            m->flags |= M17L_VMSG_F_CUT;
            sat32(&s->cut);
            return false;
        }
        m = open_msg(s);        /* it moved down in the table */
    }
    memcpy(&s->pool[s->used], frame, fb);
    s->used = (uint16_t)(s->used + fb);
    m->frames++;
    return true;
}

void m17l_vmsg_end(m17l_vmsg_store_t *s, uint32_t id)
{
    m17l_vmsg_t *m = open_msg(s);
    if (m == NULL || m->id != id)
        return;
    m->flags &= (uint8_t)~M17L_VMSG_F_OPEN;
    if (m->frames == 0)
        drop(s, (unsigned)s->n - 1u);   /* nothing arrived: no empty message in the list */
}

unsigned m17l_vmsg_count(const m17l_vmsg_store_t *s) { return s->n; }

const m17l_vmsg_t *m17l_vmsg_at(const m17l_vmsg_store_t *s, unsigned i) { return i < s->n ? &s->msg[i] : NULL; }

const m17l_vmsg_t *m17l_vmsg_find(const m17l_vmsg_store_t *s, uint32_t id)
{
    for (unsigned i = 0; id != 0 && i < s->n; i++)
        if (s->msg[i].id == id)
            return &s->msg[i];
    return NULL;
}

const uint8_t *m17l_vmsg_frame(const m17l_vmsg_store_t *s, uint32_t id, unsigned k)
{
    const m17l_vmsg_t *m = m17l_vmsg_find(s, id);
    if (m == NULL || k >= m->frames)
        return NULL;
    return &s->pool[m->off + k * m17l_vmsg_frame_bytes((m17l_vmsg_codec_t)m->codec)];
}

uint32_t m17l_vmsg_duration_ms(const m17l_vmsg_t *m) { return (uint32_t)m->frames * M17L_VMSG_FRAME_MS; }

uint32_t m17l_vmsg_size(const m17l_vmsg_t *m)
{
    return (uint32_t)m->frames * m17l_vmsg_frame_bytes((m17l_vmsg_codec_t)m->codec);
}

void m17l_vmsg_heard(m17l_vmsg_store_t *s, uint32_t id)
{
    for (unsigned i = 0; i < s->n; i++)
        if (s->msg[i].id == id)
            s->msg[i].flags &= (uint8_t)~M17L_VMSG_F_UNHEARD;
}

bool m17l_vmsg_delete(m17l_vmsg_store_t *s, uint32_t id)
{
    for (unsigned i = 0; i < s->n; i++) {
        if (s->msg[i].id == id && !(s->msg[i].flags & M17L_VMSG_F_OPEN)) {
            drop(s, i);
            return true;
        }
    }
    return false;
}
#else
typedef int m17l_vmsg_not_built_t;     /* ISO C wants a declaration in every file */
#endif
