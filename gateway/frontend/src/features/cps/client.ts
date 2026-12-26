// SPDX-License-Identifier: MIT
// What the screens need from their host: the gateway web app and the Studio app supply it differently.
export interface CpsClient {
  get<T>(path: string): Promise<T>;
  post<T>(path: string, body?: unknown): Promise<T>;
  text(path: string): Promise<string>;
  canEdit: boolean;
}

export class CpsError extends Error {
  constructor(public code: string, public detail = '') { super(code); }
}

export type Channel = { name: string; rx_hz: number; tx_hz: number | null; mode: string; power: string; bandwidth_khz: number;
  ctcss_tx: number | null; ctcss_rx: number | null; color_code: number | null; timeslot: number | null; contact: string | null; can: number | null };
export type Named = { name: string; [k: string]: unknown };
export type Group = { name: string; channels: string[]; priority?: string | null };
export type Ext = { link_mode?: string; profile?: string; note?: string; alias?: string; power_level?: string; dcs_tx?: string; dcs_rx?: string; device_name?: string };
export type Issue = { level: 'error' | 'warning'; code: string; message: string; params: Record<string, unknown> };
export type Draft = {
  target: string; version: number; dirty: boolean; head_revision_id: string | null; active_channel: string | null; can_undo: boolean; can_redo: boolean; issues: Issue[];
  limits: Record<string, unknown>;
  codeplug: { callsign: string; dmr_id: number | null; channels: Channel[]; zones: Group[]; contacts: Named[]; talkgroups: Named[]; scan_lists: Group[] };
  ext: { channels: Record<string, Ext>; profiles: Named[] };
};
export type Target = {
  id: string; label: string; callsign: string; channels: number; dirty: boolean; backups: number; head_revision_id: string | null;
  known: Record<string, string>;
  device: { binding: string; simulated: boolean; can_read: boolean; can_write: boolean; read_reason: string | null; write_reason: string | null; stages: { stage: string; available: boolean; reason: string | null }[];
    device_id: string | null; capabilities: number[] | null };
};
export type Diff = { empty: boolean; settings: { field: string; old: unknown; new: unknown }[];
  kinds: Record<string, { added: string[]; removed: string[]; reordered: boolean; changed: { name: string; fields: { field: string; old: unknown; new: unknown }[] }[] }> };

/** MHz text to whole Hz without floating point; null when it is not a frequency. */
export function toHz(s: string): number | null {
  const m = /^\s*(\d{1,4})(?:\.(\d{0,6}))?\s*$/.exec(s);
  return m ? Number(m[1]) * 1_000_000 + Number((m[2] ?? '').padEnd(6, '0')) : null;
}
export function toMHz(hz: number | null): string {
  if (hz === null) return '';
  const frac = String(hz % 1_000_000).padStart(6, '0').replace(/0+$/, '').padEnd(3, '0');
  return `${Math.floor(hz / 1_000_000)}.${frac}`;
}
