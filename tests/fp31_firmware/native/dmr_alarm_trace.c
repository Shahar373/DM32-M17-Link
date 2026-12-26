/* SPDX-License-Identifier: GPL-3.0-or-later */
/* Copyright (c) 2026 The DM32-M17-Link Authors */
/* The DMR emergency alarm, seen from outside the data service (docs/fp31/s3/OPTIMIZATION.md). Built twice from the firmware's own
 * sources, with CONFIG_DMR_DATA_ALARM_ONLY 0 and 1: what goes to the transmitter, when, and what the user is told must be the same.
 * HOST: a fake modem and clock, no radio. argv[1] "packets": data packets addressed to us, which only the full build answers. */
#include <stdio.h>
#include <string.h>
#include "config.h"
#include "dmr/dmrDataService.h"
#include "dmr/dmr_emergency.h"

static uint32_t t_ms;
static int running, answers;
static uint32_t done_at;
static bool clear_channel = true, start_ok = true;

static bool tx_start(const dmrBurst_t *b, int n, void *ctx)
{
	printf("%u tx %s n=%d ok=%d", (unsigned)t_ms, dmrDataServiceTxStartingName(), n, start_ok);
	for (int i = 0; i < n; i++) {
		printf(" [%d:", b[i].dataType);
		for (int k = 0; k < b[i].length; k++)
			printf("%02x", b[i].payload[k]);
		printf("]");
	}
	printf("\n");
	answers++;
	if (!start_ok)
		return false;
	running = 1;
	done_at = t_ms + 400;
	return true;
}

static bool is_clear(uint32_t now, void *ctx) { return clear_channel; }
static bool in_group(uint32_t tg, void *ctx) { return tg == 9; }
static void notify(const dmrDataEvent_t *e, void *ctx) { printf("%u event %d %u\n", (unsigned)t_ms, e->kind, (unsigned)e->id); }

static void run(uint32_t ms, bool can_tx, uint8_t err)
{
	dmrDataChannel_t ch = { .ownId = 4250001, .talkGroup = 91, .canTransmit = can_tx, .channelKey = 1 };
	for (uint32_t end = t_ms + ms; t_ms < end; t_ms += 5) {
		if (running && t_ms >= done_at) {
			running = 0;
			dmrDataServiceTxDone(err);
		}
		dmrDataServiceTick(t_ms, &ch);
	}
}

static void hear(const uint8_t csbk[10], bool spoil)
{
	dmrBurst_t b;
	memset(&b, 0, sizeof b);
	dmrDataBuildCSBK(csbk, &b);
	if (spoil)
		b.payload[5] ^= 1;
	dmrDataServiceRxBurst(&b, t_ms);
}

int main(int argc, char **argv)
{
	const dmrDataEnv_t env = { .txStart = tx_start, .channelClear = is_clear, .inRxGroup = in_group, .notify = notify };
	uint8_t c[10];

	dmrDataServiceInit(&env);
	t_ms = 1000;
	run(100, true, 0);
	if (argc > 1 && strcmp(argv[1], "packets") == 0) {
		/* a confirmed packet to us from another radio, whole */
		static dmrBurst_t p[DMR_DATA_MAX_BURSTS];
		const uint8_t data[20] = "twenty bytes of text";
		int n = dmrDataBuildConfirmed(DMR_SAP_IP, 4250001, 4250002, data, sizeof data, DMR_TYPE_RATE_1_2, 0, true, ~0ULL, 2, p, DMR_DATA_MAX_BURSTS);
		for (int i = 0; i < n; i++, t_ms += 60)
			dmrDataServiceRxBurst(&p[i], t_ms);
		answers = 0;
		run(3000, true, 0);
		printf("bursts=%d answers=%d\n", n, answers);
		return 0;
	}
	/* sent: to a group, to one radio, three tries, over a busy channel, a refused start, a failed transmission, a cancel */
	printf("start %d\n", dmrDataServiceEmergencyAlarm(91, true, DMR_FID_MOTOROLA, 3)); run(8000, true, 0);
	printf("start %d\n", dmrDataServiceEmergencyAlarm(4250002, false, DMR_FID_ETSI, 2));
	printf("again %d busy %d\n", dmrDataServiceEmergencyAlarm(91, true, DMR_FID_ETSI, 1), dmrDataServiceEmergencyAlarmBusy()); run(6000, true, 0);
	clear_channel = false;
	printf("start %d\n", dmrDataServiceEmergencyAlarm(91, true, DMR_FID_ETSI, 2)); run(4000, true, 0);
	clear_channel = true; run(6000, true, 0);
	clear_channel = false;
	printf("start %d\n", dmrDataServiceEmergencyAlarm(91, true, DMR_FID_ETSI, 1)); run(15000, true, 0);
	clear_channel = true;
	start_ok = false;
	printf("start %d\n", dmrDataServiceEmergencyAlarm(91, true, DMR_FID_ETSI, 1)); run(50, true, 0);
	start_ok = true; run(4000, true, 0);
	printf("start %d\n", dmrDataServiceEmergencyAlarm(91, true, DMR_FID_ETSI, 1)); run(4000, true, 3);
	printf("start %d\n", dmrDataServiceEmergencyAlarm(91, true, DMR_FID_ETSI, 3)); run(500, true, 0);
	dmrDataServiceEmergencyAlarmCancel(); run(6000, true, 0);
	printf("start %d\n", dmrDataServiceEmergencyAlarm(91, true, DMR_FID_ETSI, 3)); run(500, true, 0); run(4000, false, 0);
	printf("not allowed %d\n", dmrDataServiceEmergencyAlarm(91, true, DMR_FID_ETSI, 1));
	run(100, true, 0);
	/* heard: our group, a listen-list group, another group, us, another radio, our own repeated, a spoiled CRC */
	static const struct { uint32_t dst; bool group; uint32_t src; bool spoil; } h[] = { { 91, true, 4250002, false }, { 9, true, 4250003, false },
		{ 77, true, 4250004, false }, { 4250001, false, 4250005, false }, { 4250009, false, 4250006, false }, { 91, true, 4250001, false },
		{ 91, true, 4250007, true } };
	for (unsigned i = 0; i < sizeof h / sizeof h[0]; i++) {
		dmrDataBuildEmergencyAlarm(h[i].dst, h[i].src, h[i].group, DMR_FID_ETSI, c);
		hear(c, h[i].spoil);
		run(200, true, 0);
	}
	printf("end\n");
	return 0;
}
