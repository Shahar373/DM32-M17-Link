// SPDX-License-Identifier: MIT
// RC2.3 C3: feed FIRMWARE-generated packets (the C2 transmit stage's 24 h host-harness log) into a SIMULATED gateway
// started with --rc23-demo, through POST /api/v1/telemetry/rc23/inject. The last `minutes` of the log are replayed with
// the original spacing, ending now. SIMULATION / SYNTHETIC: no radio, no RF.
import fs from 'node:fs';
import path from 'node:path';
import zlib from 'node:zlib';
import { REPO, apiCall } from './lib.mjs';

const CS = ' ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-/.';
export function callsign(v) {
  if (v === 0xFFFFFFFFFFFF) return '@ALL';
  let s = '';
  while (v > 0) { s += CS[v % 40]; v = Math.floor(v / 40); }
  return s;
}

export function lastPackets(minutes = 60) {
  const src = path.join(REPO, 'docs', 'rc2-3', 'data', 'c2_endurance_24h.jsonl.gz');
  const rows = zlib.gunzipSync(fs.readFileSync(src)).toString('utf8').trim().split('\n').map((l) => JSON.parse(l));
  const end = rows[rows.length - 1].t_ms;
  return rows.filter((r) => r.t_ms > end - minutes * 60000).map((r) => ({ ...r, rel_s: (r.t_ms - end) / 1000 }));
}

export async function feed(base, { minutes = 60, extra = [] } = {}) {
  const now = Date.now() / 1000;
  const pk = lastPackets(minutes);
  const frames = pk.map((r) => ({ src: '4X1XYZ', dst: callsign(r.dst), hex: r.hex, rx_time: now + r.rel_s })).concat(extra);
  await apiCall(base, 'POST', '/telemetry/rc23/inject', { frames });
  return frames.length;
}
