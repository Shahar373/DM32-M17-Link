// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Voice message store (firmware/apps/m17l_vmsg.c, Phase 11.8 prototype): the sizes of 3, 5, 10, 15 and 30 s at
// Codec 2 3200 and 1600, frames played back byte for byte, eviction of the oldest finished message, a message cut
// when the pool fills, delete and packing, and the limits (one open message, unknown codec, the table's size).
// Frames are made-up byte patterns: nothing here is audio.
#include <stdio.h>
#include <string.h>

#include "m17l_vmsg.h"

static int fails, checks;

#define CHECK(c, ...) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d: ", __FILE__, __LINE__); \
	printf(__VA_ARGS__); printf("\n"); } } while (0)

static m17l_vmsg_store_t st;

// A frame that names its message and its index, so a moved or mixed-up frame shows
static void pattern(uint8_t *f, unsigned n, uint32_t id, unsigned k)
{
	for (unsigned i = 0; i < n; i++)
		f[i] = (uint8_t)(id * 31u + k * 7u + i);
}

// Record ms of audio from peer; returns the id (0 on failure) and whether every frame was kept
static uint32_t record(uint64_t peer, m17l_vmsg_codec_t c, uint32_t ms, bool *whole)
{
	uint8_t f[16];
	unsigned fb = m17l_vmsg_frame_bytes(c);
	uint32_t id = m17l_vmsg_begin(&st, peer, c, 1000u);
	bool all = id != 0;
	for (unsigned k = 0; id != 0 && k < ms / M17L_VMSG_FRAME_MS; k++) {
		pattern(f, fb, id, k);
		if (!m17l_vmsg_append(&st, id, f)) {
			all = false;
			break;
		}
	}
	m17l_vmsg_end(&st, id);
	if (whole != NULL)
		*whole = all;
	return id;
}

static bool intact(uint32_t id)
{
	const m17l_vmsg_t *m = m17l_vmsg_find(&st, id);
	if (m == NULL)
		return false;
	uint8_t f[16];
	unsigned fb = m17l_vmsg_frame_bytes((m17l_vmsg_codec_t)m->codec);
	for (unsigned k = 0; k < m->frames; k++) {
		pattern(f, fb, id, k);
		const uint8_t *p = m17l_vmsg_frame(&st, id, k);
		if (p == NULL || memcmp(p, f, fb) != 0)
			return false;
	}
	return m17l_vmsg_frame(&st, id, m->frames) == NULL;
}

static void test_sizes(void)
{
	// The brief's table: bytes of codec data for 3, 5, 10, 15 and 30 s (40 ms frames; 3200: 400 B/s, 1600: 200 B/s)
	static const struct { uint32_t s, b3200, b1600; } t[] = {
		{ 3, 1200, 600 }, { 5, 2000, 1000 }, { 10, 4000, 2000 }, { 15, 6000, 3000 }, { 30, 12000, 6000 },
	};
	for (unsigned i = 0; i < sizeof t / sizeof t[0]; i++) {
		CHECK(m17l_vmsg_bytes_for(M17L_VMSG_3200, t[i].s * 1000u) == t[i].b3200, "%u s at 3200: %u", (unsigned)t[i].s,
			(unsigned)m17l_vmsg_bytes_for(M17L_VMSG_3200, t[i].s * 1000u));
		CHECK(m17l_vmsg_bytes_for(M17L_VMSG_1600, t[i].s * 1000u) == t[i].b1600, "%u s at 1600: %u", (unsigned)t[i].s,
			(unsigned)m17l_vmsg_bytes_for(M17L_VMSG_1600, t[i].s * 1000u));
	}
	CHECK(m17l_vmsg_bytes_for(M17L_VMSG_3200, 41) == 32, "a part frame counts whole");
	CHECK(m17l_vmsg_frame_bytes((m17l_vmsg_codec_t)7) == 0, "unknown codec");
}

static void test_record_play(void)
{
	bool whole;
	m17l_vmsg_init(&st);
	uint32_t a = record(0x1111, M17L_VMSG_3200, 3000, &whole);
	CHECK(a != 0 && whole && intact(a), "3 s at 3200 kept and played back");
	const m17l_vmsg_t *m = m17l_vmsg_find(&st, a);
	CHECK(m != NULL && m17l_vmsg_duration_ms(m) == 3000 && m17l_vmsg_size(m) == 1200, "3 s: %u ms, %u B",
		m ? (unsigned)m17l_vmsg_duration_ms(m) : 0u, m ? (unsigned)m17l_vmsg_size(m) : 0u);
	CHECK(m != NULL && !(m->flags & M17L_VMSG_F_OPEN) && (m->flags & M17L_VMSG_F_UNHEARD), "finished, unheard");
	m17l_vmsg_heard(&st, a);
	CHECK(m != NULL && !(m->flags & M17L_VMSG_F_UNHEARD), "heard");
	uint32_t b = record(0x2222, M17L_VMSG_1600, 5000, &whole);
	CHECK(b != 0 && whole && intact(b) && intact(a), "5 s at 1600 next to it");
	CHECK(st.used == 1200 + 1000, "pool use %u", st.used);
	// an empty message is not kept
	uint32_t e = m17l_vmsg_begin(&st, 0x3333, M17L_VMSG_3200, 0);
	m17l_vmsg_end(&st, e);
	CHECK(m17l_vmsg_count(&st) == 2 && m17l_vmsg_find(&st, e) == NULL, "empty message dropped");
}

static void test_limits(void)
{
	m17l_vmsg_init(&st);
	uint32_t a = m17l_vmsg_begin(&st, 1, M17L_VMSG_3200, 0);
	CHECK(a != 0 && m17l_vmsg_begin(&st, 2, M17L_VMSG_3200, 0) == 0, "one open message at a time");
	CHECK(!m17l_vmsg_append(&st, a + 1, (const uint8_t[16]){ 0 }), "a frame for another id is refused");
	CHECK(!m17l_vmsg_delete(&st, a), "the open message cannot be deleted");
	m17l_vmsg_end(&st, a);
	CHECK(m17l_vmsg_begin(&st, 2, (m17l_vmsg_codec_t)9, 0) == 0, "unknown codec refused");
	// the table: M17L_VMSG_MAX short messages, then one more evicts the oldest
	m17l_vmsg_init(&st);
	uint32_t first = 0;
	for (unsigned i = 0; i < M17L_VMSG_MAX + 1u; i++) {
		uint32_t id = record(100 + i, M17L_VMSG_1600, 400, NULL);
		if (i == 0)
			first = id;
	}
	CHECK(m17l_vmsg_count(&st) == M17L_VMSG_MAX && m17l_vmsg_find(&st, first) == NULL && st.evicted == 1,
		"table full: oldest evicted (%u kept, %u evicted)", m17l_vmsg_count(&st), (unsigned)st.evicted);
	for (unsigned i = 0; i < m17l_vmsg_count(&st); i++)
		CHECK(intact(m17l_vmsg_at(&st, i)->id), "message %u intact after eviction", i);
}

static void test_pool_full(void)
{
	bool whole;
	m17l_vmsg_init(&st);
	// 15 s of 3200 is 6000 B: fits the 6144 B pool
	uint32_t a = record(1, M17L_VMSG_3200, 15000, &whole);
	CHECK(a != 0 && whole && intact(a), "15 s at 3200 fits");
	// 10 s more: the 15 s message is evicted to make room
	uint32_t b = record(2, M17L_VMSG_3200, 10000, &whole);
	CHECK(b != 0 && whole && intact(b) && m17l_vmsg_find(&st, a) == NULL && st.evicted == 1, "oldest evicted for room");
	// 30 s alone: 12000 B in a 6144 B pool. Everything else goes, then it is cut at the pool's size
	uint32_t c = record(3, M17L_VMSG_3200, 30000, &whole);
	const m17l_vmsg_t *m = m17l_vmsg_find(&st, c);
	CHECK(c != 0 && !whole && m != NULL && (m->flags & M17L_VMSG_F_CUT) && st.cut == 1, "30 s cut");
	CHECK(m != NULL && m17l_vmsg_size(m) == (M17L_VMSG_POOL / 16u) * 16u && intact(c), "cut at %u B, frames intact",
		m ? (unsigned)m17l_vmsg_size(m) : 0u);
	CHECK(st.used <= M17L_VMSG_POOL, "never past the pool");
	// 30 s at 1600 is 6000 B: fits after the cut one is deleted
	CHECK(m17l_vmsg_delete(&st, c) && st.used == 0 && m17l_vmsg_count(&st) == 0, "delete packs the pool");
	uint32_t d = record(4, M17L_VMSG_1600, 30000, &whole);
	CHECK(d != 0 && whole && intact(d), "30 s at 1600 fits");
}

static void test_delete_middle(void)
{
	m17l_vmsg_init(&st);
	uint32_t a = record(1, M17L_VMSG_1600, 1000, NULL);
	uint32_t b = record(2, M17L_VMSG_3200, 2000, NULL);
	uint32_t c = record(3, M17L_VMSG_1600, 3000, NULL);
	CHECK(m17l_vmsg_delete(&st, b), "delete the middle one");
	CHECK(intact(a) && intact(c) && st.used == 200 + 600, "the others intact and packed (%u B)", st.used);
	CHECK(!m17l_vmsg_delete(&st, b), "deleted once only");
}

static void test_zeroed(void)
{
	// a static store, never initialized: the first id is still non-zero
	memset(&st, 0, sizeof st);
	uint32_t a = record(1, M17L_VMSG_3200, 400, NULL);
	CHECK(a != 0 && intact(a), "zeroed store: id %u", (unsigned)a);
}

int main(void)
{
	test_sizes();
	test_record_play();
	test_limits();
	test_pool_full();
	test_delete_middle();
	test_zeroed();
	printf("%d checks, %d failed\n", checks, fails);
	return fails != 0;
}
