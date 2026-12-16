/* SPDX-License-Identifier: MIT */
/* Synthetic NOR flash (SIMULATION ONLY). See m17s_sim.h. */
#include "m17s_sim.h"

#include <stdlib.h>
#include <string.h>

uint64_t m17s_sim_rand(m17s_sim_t *f)
{
    /* xorshift64*: deterministic for a given seed */
    uint64_t x = f->rng;
    x ^= x >> 12;
    x ^= x << 25;
    x ^= x >> 27;
    f->rng = x;
    return x * 0x2545F4914F6CDD1DULL;
}

int m17s_sim_init(m17s_sim_t *f, uint32_t sector_size, uint32_t sector_count, uint32_t page_size, uint32_t prog_unit,
                  uint64_t seed)
{
    memset(f, 0, sizeof(*f));
    uint64_t size = (uint64_t)sector_size * sector_count;
    f->mem = (uint8_t *)malloc((size_t)size);
    f->erase_count = (uint32_t *)calloc(sector_count, sizeof(uint32_t));
    f->page_progs = (uint16_t *)calloc((size_t)(size / page_size), sizeof(uint16_t));
    f->progd = (uint8_t *)calloc((size_t)size, 1);
    if (!f->mem || !f->erase_count || !f->page_progs || !f->progd) {
        m17s_sim_free(f);
        return -1;
    }
    memset(f->mem, 0xFF, (size_t)size);
    f->sector_size = sector_size;
    f->sector_count = sector_count;
    f->page_size = page_size;
    f->prog_unit = prog_unit;
    f->powered = true;
    f->ops_to_cut = -1;
    f->rng = seed ? seed : 0x9E3779B97F4A7C15ULL;
    return 0;
}

void m17s_sim_free(m17s_sim_t *f)
{
    free(f->mem);
    free(f->erase_count);
    free(f->page_progs);
    free(f->progd);
    f->progd = NULL;
    f->mem = NULL;
    f->erase_count = NULL;
    f->page_progs = NULL;
}

void m17s_sim_cut_after(m17s_sim_t *f, int64_t n, m17s_cut_mode_t mode)
{
    f->ops_to_cut = n;
    f->cut_mode = mode;
}

void m17s_sim_power_on(m17s_sim_t *f)
{
    f->powered = true;
    f->ops_to_cut = -1;
    f->cut_next_erase = false;
}

void m17s_sim_cut_erase(m17s_sim_t *f, m17s_cut_mode_t mode)
{
    f->cut_next_erase = true;
    f->cut_mode = mode;
}

void m17s_sim_flip(m17s_sim_t *f, uint32_t addr, unsigned bit)
{
    f->mem[addr] ^= (uint8_t)(1u << (bit & 7u));
}

static uint32_t total(const m17s_sim_t *f)
{
    return f->sector_size * f->sector_count;
}

/* true when this operation is the torn one */
static bool cut_now(m17s_sim_t *f)
{
    if (f->ops_to_cut < 0) {
        return false;
    }
    if (f->ops_to_cut == 0) {
        f->powered = false;
        f->cuts++;
        f->ops_to_cut = -1;
        return true;
    }
    f->ops_to_cut--;
    return false;
}

static int sim_read(void *ctx, uint32_t off, void *buf, uint32_t len)
{
    m17s_sim_t *f = (m17s_sim_t *)ctx;
    if (!f->powered || off > total(f) || len > total(f) - off) {
        return -1;
    }
    memcpy(buf, f->mem + off, len);
    f->reads++;
    f->read_bytes += len;
    f->t_us += (4.0 + len) * 8.0 * 1e6 / M17S_SIM_SPI_HZ;
    return 0;
}

static int sim_prog(void *ctx, uint32_t off, const void *buf, uint32_t len)
{
    m17s_sim_t *f = (m17s_sim_t *)ctx;
    const uint8_t *d = (const uint8_t *)buf;
    if (!f->powered || off > total(f) || len > total(f) - off || len == 0) {
        return -1;
    }
    if (off / f->page_size != (off + len - 1u) / f->page_size) {
        f->violations_page++;   /* a real SPI NOR would wrap inside the page */
        return -1;
    }
    if (off % f->prog_unit || len % f->prog_unit) {
        f->violations_align++;
        return -1;
    }
    bool needs01 = false;
    for (uint32_t i = 0; i < len; i++) {
        needs01 = needs01 || (d[i] & ~f->mem[off + i]) != 0;
    }
    if (needs01) {
        f->violations_01++;
        if (f->strict) {
            return -1;
        }
    }
    uint32_t pg = off / f->page_size;
    if (f->page_progs[pg] < 0xFFFFu) {
        f->page_progs[pg]++;
    }
    if (f->page_progs[pg] > f->max_page_progs) {
        f->max_page_progs = f->page_progs[pg];
    }
    uint32_t again = 0;
    for (uint32_t i = 0; i < len; i++) {
        again += f->progd[off + i];
        f->progd[off + i] = 1;
    }
    if (again) {
        f->reprog_ops++;
        f->reprog_bytes += again;
    }
    f->progs++;
    f->prog_bytes += len;
    f->t_us += (4.0 + len) * 8.0 * 1e6 / M17S_SIM_SPI_HZ + M17S_SIM_TPP_US;
    if (cut_now(f)) {
        if (f->cut_mode == M17S_CUT_PREFIX) {
            uint32_t k = (uint32_t)(m17s_sim_rand(f) % len);   /* bytes fully done */
            for (uint32_t i = 0; i < k; i++) {
                f->mem[off + i] &= d[i];
            }
            uint8_t partial = (uint8_t)m17s_sim_rand(f);     /* the byte in progress: some of its bits */
            f->mem[off + k] &= (uint8_t)(d[k] | partial);
        } else {
            for (uint32_t i = 0; i < len; i++) {
                f->mem[off + i] &= (uint8_t)(d[i] | (uint8_t)m17s_sim_rand(f));
            }
        }
        return -1;
    }
    for (uint32_t i = 0; i < len; i++) {
        f->mem[off + i] &= d[i];
    }
    return 0;
}

static int sim_erase(void *ctx, uint32_t sector)
{
    m17s_sim_t *f = (m17s_sim_t *)ctx;
    if (!f->powered || sector >= f->sector_count) {
        return -1;
    }
    uint8_t *p = f->mem + (size_t)sector * f->sector_size;
    f->erases++;
    f->erase_count[sector]++;
    f->t_us += M17S_SIM_TSE_US * (f->sector_size / 4096.0);
    uint32_t pp = f->sector_size / f->page_size;
    memset(f->page_progs + (size_t)sector * pp, 0, pp * sizeof(uint16_t));
    memset(f->progd + (size_t)sector * f->sector_size, 0, f->sector_size);
    bool torn = cut_now(f);
    if (f->cut_next_erase) {
        f->cut_next_erase = false;
        f->powered = false;
        f->cuts++;
        torn = true;
    }
    if (torn) {
        if (f->cut_mode == M17S_CUT_PREFIX) {
            uint32_t k = (uint32_t)(m17s_sim_rand(f) % f->sector_size);
            memset(p, 0xFF, k);
        } else {
            for (uint32_t i = 0; i < f->sector_size; i++) {
                p[i] |= (uint8_t)m17s_sim_rand(f);
            }
        }
        return -1;
    }
    memset(p, 0xFF, f->sector_size);
    if (f->wear_limit && f->erase_count[sector] > f->wear_limit) {
        /* worn out: a few bits stay programmed */
        for (int i = 0; i < 4; i++) {
            p[m17s_sim_rand(f) % f->sector_size] &= (uint8_t)~(1u << (m17s_sim_rand(f) & 7u));
        }
    }
    return 0;
}

void m17s_sim_dev(m17s_sim_t *f, m17s_dev_t *dev)
{
    dev->ctx = f;
    dev->sector_size = f->sector_size;
    dev->sector_count = f->sector_count;
    dev->prog_unit = f->prog_unit;
    dev->page_size = f->page_size;
    dev->read = sim_read;
    dev->prog = sim_prog;
    dev->erase = sim_erase;
}
