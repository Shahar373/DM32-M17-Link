/* SPDX-License-Identifier: MIT */
/*
 * Synthetic NOR flash for host tests (Phase 18A). SIMULATION ONLY: nothing here touches a device.
 *
 * Models: erased state 0xFF; programming can only clear bits (new = old & data); a program may not cross a page;
 * programs must be aligned to the program unit; erase works on whole sectors; per-sector erase counts; per-page
 * count of program operations since the last erase (partial-program count, "NOP"); an optional wear-out limit after
 * which an erase leaves random bits; power cuts that tear the operation in progress, either as a prefix (the first k
 * bytes done) or scattered (any subset of the bits being cleared, or of the bytes being erased); and explicit bit
 * flips. Timing is ESTIMATED from datasheet-class figures, not measured on the DM-32UV's chip.
 */
#ifndef M17S_SIM_H
#define M17S_SIM_H

#include <stdbool.h>
#include <stdint.h>

#include "m17s.h"

typedef enum { M17S_CUT_PREFIX, M17S_CUT_SCATTER } m17s_cut_mode_t;

typedef struct {
    uint8_t *mem;
    uint32_t sector_size, sector_count, page_size, prog_unit;
    uint32_t *erase_count;      /* per sector */
    uint16_t *page_progs;       /* per page: program operations since its sector's erase */
    uint32_t wear_limit;        /* 0: none; past it an erase may leave bits programmed */
    bool strict;                /* refuse a program that would need a 0 -> 1 change (reports it either way) */
    /* power */
    bool powered;
    int64_t ops_to_cut;         /* -1: no cut planned; 0: the next program or erase is torn, then power is off */
    bool cut_next_erase;        /* tear the next erase, whatever programs come before it */
    m17s_cut_mode_t cut_mode;
    uint64_t rng;
    /* counters */
    uint64_t reads, read_bytes, progs, prog_bytes, erases, cuts, violations_page, violations_align, violations_01;
    uint32_t max_page_progs;
    double t_us;                /* estimated device time */
    /* Phase 18B: bytes covered by a second program operation since their sector's erase (the NOP question at byte
     * level). A program that rewrites an already-programmed byte, even with the same value, counts. */
    uint8_t *progd;             /* per byte: programmed since erase */
    uint64_t reprog_ops, reprog_bytes;
} m17s_sim_t;

/* Timing model (ESTIMATED): SPI at 21 MHz (RadioFoundry's divider, hardware-dm32.md 3.2), 4 command/address bytes
 * per transfer; page program 0.7 ms typical; 4 KB sector erase 45 ms typical. Worst cases: 3 ms, 400 ms. */
#define M17S_SIM_SPI_HZ 21000000.0
#define M17S_SIM_TPP_US 700.0
#define M17S_SIM_TSE_US 45000.0

int m17s_sim_init(m17s_sim_t *f, uint32_t sector_size, uint32_t sector_count, uint32_t page_size, uint32_t prog_unit,
                  uint64_t seed);
void m17s_sim_free(m17s_sim_t *f);
void m17s_sim_dev(m17s_sim_t *f, m17s_dev_t *dev);
/* Tear the n-th program or erase from now (0 = the next one); power stays off until m17s_sim_power_on */
void m17s_sim_cut_after(m17s_sim_t *f, int64_t n, m17s_cut_mode_t mode);
void m17s_sim_power_on(m17s_sim_t *f);
/* Tear the next erase (programs before it run normally) */
void m17s_sim_cut_erase(m17s_sim_t *f, m17s_cut_mode_t mode);
void m17s_sim_flip(m17s_sim_t *f, uint32_t addr, unsigned bit);
uint64_t m17s_sim_rand(m17s_sim_t *f);

#endif
