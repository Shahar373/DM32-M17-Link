// SPDX-License-Identifier: MIT
// The little of the firmware that core/lab/lrdlab.c touches, for the computer (host_stub.c, lab-host/simradio.py). The numbers
// are RadioFoundry's; proto_check.c compares them with the real headers when the image is built (build_lab.sh check)
#ifndef HOST_STUB_H
#define HOST_STUB_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define DL_HDR		6u
#define DL_REPLY_MAX	1024u
#define DL_REPLY_FLAG	0x80u
enum { DL_CMD_PING = 0x01, DL_CMD_VERSION = 0x02, DL_CMD_GET_DIAG = 0x03, DL_CMD_GET_LOG = 0x08, DL_CMD_GET_VIEW = 0x09, DL_CMD_RADIO = 0x0A,
	DL_CMD_INFO_CHIP = 0x0B };
enum { DL_ST_OK, DL_ST_UNKNOWN_CMD, DL_ST_BAD_ARG, DL_ST_BUSY, DL_ST_UNAVAILABLE, DL_ST_BAD_CRC, DL_ST_TOO_LONG, DL_ST_REFUSED };
enum { DL_OP_VFO = 4, DL_OP_VFO_SET = 5, DL_OP_DMR_FIELDS = 31 };
enum { RADIO_MODE_FM, RADIO_MODE_DMR };
size_t dl_frame(uint8_t *buf, uint8_t cmd, uint8_t seq, uint16_t len);

typedef enum { RS_IDLE, RS_RX } radio_state_t;
typedef struct { struct { uint32_t rx_hz; } ch; } radio_view_t;
extern radio_view_t hostlink_view;
void radio_get_view(radio_view_t *v);
radio_state_t radio_get_state(void);
typedef struct { bool (*rx_start)(void); void (*rx_stop)(void); } hal_baseband_t;
typedef struct { const hal_baseband_t *baseband; bool (*chip_reg)(uint8_t chip, uint8_t page, uint8_t reg, uint32_t *v, bool write); } board_t;
extern const board_t board;
char dm32_rf_setup(void);
uint32_t hal_millis(void);
size_t hostlink_write(const uint8_t *b, size_t n);
void hrc_host_uart_baud(uint32_t rate);
#define dlog(...)	((void)0)

#define PIN_UHF_PA	0x23
#define PIN_VHF_PA	0x37
uint32_t *stub_reg(uint32_t addr);
#define REG32(a)	(*stub_reg((uint32_t)(a)))
#define GPIOB_BASE	0x14100000u
#define GPIO_DR		0x00u
#define GPIO_DDR	0x04u
#define GPIO_EXT	0x50u
#define DAC_BASE	0x140F0000u
#define DAC_PD_CTRL	REG32(DAC_BASE + 0x00)
#define DAC_DATA_B	REG32(DAC_BASE + 0x0C)
#define HRC7000_REG_BASE	0x11000000u
enum { C7_AUDIO_CONTROL = 0x80, C7_WORK_MODE = 0x100, C7_RF_MODE = 0x104, C7_SYS_INTERP_MASK = 0x39C, C7_LAYER2_CONTROL = 0x400,
	C7_LAYER2_SLOTON = 0x404, C7_LAYER2_TXRX_CTRL = 0x408, C7_FM_BANDWIDTH = 0x500, C7_FM_DEV_COEF = 0x504, C7_FM_SQL = 0x508, C7_FM_PTT = 0x560 };
#endif
