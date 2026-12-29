// S8 review evidence. The firmware's own debuglink_chipreg.c and dl_mem.c; memory is an array here. SIMULATION
#include <stdint.h>
#include <stdbool.h>
#include <string.h>
#include "config.h"
#include "board.h"
#include "debuglink/dl_mem.h"
#include "debuglink/debuglink_proto.h"
static uint8_t sram[0x8000]; static uint32_t t;
size_t debuglink_cmd_chip_reg(const uint8_t *req, uint16_t len, uint8_t *out, size_t cap);
static uint32_t rd(uint32_t a, uint8_t w) { uint32_t v = 0; memcpy(&v, &sram[a & 0x7FFF], w); return v; }
static void wr(uint32_t a, uint8_t w, uint32_t v) { memcpy(&sram[a & 0x7FFF], &v, w); }
static bool no(uint32_t a, uint32_t n) { (void)a; (void)n; return false; }
size_t debuglink_cmd_mem(const uint8_t *req, uint16_t len, uint8_t *out, size_t cap) { dl_mem_io_t io = { rd, wr, 0, no }; return dl_mem_cmd(&io, req, len, out, cap, t); }
bool debuglink_transmitting(void) { return false; }
void dlog(const char *f, ...) { (void)f; }
uint32_t hal_millis(void) { return t; }
int ask(const uint8_t *req, int n, uint8_t *out, uint32_t now) { t = now; return (int)debuglink_cmd_chip_reg(req, (uint16_t)n, out, 300); }

void poke(uint32_t a, uint32_t v) { wr(a, 4, v); }   // added by Session 7: a stray write that does not come over the cable
