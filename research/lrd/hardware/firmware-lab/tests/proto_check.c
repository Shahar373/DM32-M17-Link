// SPDX-License-Identifier: MIT
// The numbers host_stub.h and lab-host/lrdhost.py use, against the real headers. Compiled, never run
#include "debuglink/debuglink.h"
#include "debuglink/debuglink_proto.h"
#include "hal_radio.h"
#include "modem/hrc7000/hrc7000.h"
#include "lab/lrdwire.h"
#define SAME(a, b)	_Static_assert((a) == (b), #a)
SAME(DL_SOF1, 0xA5); SAME(DL_SOF2, 0x5A); SAME(DL_HDR, 6); SAME(DL_REPLY_MAX, 1024); SAME(DL_REPLY_FLAG, 0x80); SAME(DL_CRC_INIT, 0xFFFF);
SAME(DL_CMD_PING, 0x01); SAME(DL_CMD_VERSION, 0x02); SAME(DL_CMD_GET_DIAG, 0x03); SAME(DL_CMD_GET_LOG, 0x08); SAME(DL_CMD_GET_VIEW, 0x09);
SAME(DL_CMD_RADIO, 0x0A); SAME(DL_CMD_INFO_CHIP, 0x0B); SAME(DL_CMD_ERROR, 0xFF);
SAME(DL_ST_OK, 0); SAME(DL_ST_BAD_ARG, 2); SAME(DL_ST_BUSY, 3); SAME(DL_ST_UNAVAILABLE, 4); SAME(DL_ST_REFUSED, 7);
SAME(DL_OP_VFO, 4); SAME(DL_OP_VFO_SET, 5); SAME(DL_OP_DMR_FIELDS, 31); SAME(RADIO_MODE_DMR, 1);
SAME(C7_AUDIO_CONTROL, 0x80); SAME(C7_WORK_MODE, 0x100); SAME(C7_SYS_INTERP_MASK, 0x39C); SAME(C7_LAYER2_TXRX_CTRL, 0x408);
SAME(C7_FM_BANDWIDTH, 0x500); SAME(C7_FM_DEV_COEF, 0x504); SAME(C7_FM_SQL, 0x508); SAME(C7_FM_PTT, 0x560);
SAME(LRD_DATA_LEN, 526); SAME(sizeof(lrd_block_t), 524);
