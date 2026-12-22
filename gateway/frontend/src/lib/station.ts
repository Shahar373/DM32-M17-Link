// SPDX-License-Identifier: MIT
// Four states of a field station that must never be merged: when it was last heard (any reception), where it was
// (position), what its own GPS said (DT1), and how old its device telemetry is. A radio has no session, so there is no
// "connected": only how long ago something arrived. Every function returns "unknown"/"never" rather than guessing.
import type { Tone } from '../components/ui';
import type { PosStatus } from '../api/types';

export interface Thresholds { staleS: number; lostS: number; telemetryStaleS: number }
/** The gateway's own defaults, used only until /settings has answered. */
export const DEFAULT_THRESHOLDS: Thresholds = { staleS: 300, lostS: 1800, telemetryStaleS: 600 };

export type Heard = 'never' | 'recent' | 'quiet' | 'silent';
export function heardState(age: number | null, th: Thresholds): Heard {
  if (age == null) return 'never';
  return age < th.staleS ? 'recent' : age < th.lostS ? 'quiet' : 'silent';
}
export const HEARD_TONE: Record<Heard, Tone> = { never: 'idle', recent: 'ok', quiet: 'warn', silent: 'bad' };

export type Freshness = 'never' | 'fresh' | 'stale';
export function freshness(age: number | null, th: Thresholds): Freshness {
  if (age == null) return 'never';
  return age < th.telemetryStaleS ? 'fresh' : 'stale';
}
export const FRESH_TONE: Record<Freshness, Tone> = { never: 'idle', fresh: 'ok', stale: 'warn' };

/** `noFix`: the device's last location report said it has no fix (a position shown is then an older one). */
export type PosState = PosStatus | 'nofix';
export function positionState(status: PosStatus | null | undefined, noFixSince: number | null | undefined): PosState {
  if (noFixSince != null) return 'nofix';
  return status ?? 'missing';
}
export const POSITION_TONE: Record<PosState, Tone> = { valid: 'ok', stale: 'warn', lost: 'bad', missing: 'idle', nofix: 'warn' };

export type DeviceGps = 'fix' | 'fix_3d' | 'no_fix' | 'unreported';
export function deviceGps(v: string | null | undefined): DeviceGps {
  return v === 'fix' || v === 'fix_3d' || v === 'no_fix' ? v : 'unreported';
}
export const GPS_TONE: Record<DeviceGps, Tone> = { fix: 'ok', fix_3d: 'ok', no_fix: 'warn', unreported: 'idle' };
