// SPDX-License-Identifier: MIT
// Shapes of /api/v1/lab (gateway/vgw/m17link_vgw/api/routers/lab.py).

export type Link = 'a_to_b' | 'b_to_a';
export type MetricName = 'frame_loss' | 'rssi' | 'snr' | 'max_consecutive_loss' | 'crc_fail' | 'sync_loss' | 'ack_latency';

export interface Experiment { id: string; created: number; ended: number | null; records: number; from: number | null; to: number | null;
  meta: { name?: string; category?: string; mode_policy?: string } }
export interface ExperimentList { experiments: Experiment[]; recording: string | null; can_record: boolean }
export interface Ci { p: number; lo: number; hi: number; n: number; k: number; max_consecutive_loss?: number; transmissions?: number }
export interface Summary { records: number; from: number | null; to: number | null; categories: string[];
  links: Record<Link, { frames: Ci | null; messages: { delivered: Ci | null; unknown: number; pending: number; ack_latency_s: { median: number; p95: number; n: number } | null }; last_evidence_utc: number | null }> }
export interface SeriesPoint { t: number; min: number | null; mean: number | null; max: number | null; n: number }
export interface Series { unit: string; kinds: string[]; unavailable: number; samples: number; points: SeriesPoint[] }
export interface Station { lat?: number; lon?: number; callsign?: string; age_s?: number | null; age_from_report_s?: number; stale?: boolean;
  no_fix_since?: number; validity?: string }
export interface MapData { metric: string; unit: string; link: Link; stations: { A?: Station; B?: Station };
  routes: { A: [number, number, number][]; B: [number, number, number][] };
  points: { lat: number; lon: number; value: number | null; kind: string; utc: number; why: string | null; joined: boolean }[];
  markers: { lat: number; lon: number; note: string; utc: number }[];
  relative: { distance_m: number; bearing_deg: number | null; cardinal: string | null; stale: boolean } | null;
  withheld_by_privacy: number; unplaced: number }
export interface LabEvent { utc: number; type: string; link: string; state?: string; latency_s?: number | null; note?: string; from?: string; to?: string;
  count?: number; duration_s?: number }
export interface Events { total: number; events: LabEvent[] }
export interface CompareData { rows: { link: Link; policy: string; frames: Ci | null; messages: Ci | null }[];
  verdicts: { link: Link; metric: 'frames' | 'messages'; verdict: string; policy?: string | null }[]; min_n: number; categories: string[] }
export interface Ranges { checkpoints_km: number[]; field_evidence: boolean;
  metrics: Record<'voice' | 'text' | 'position' | 'recovery', { farthest_met_km: number | null; established: boolean; points: { km: number; state: string }[] }> }
export interface Offline { packages: { name: string | null; available: boolean; terms_known: boolean }[]; any_available: boolean }
export interface Preview { records: number; with_coordinates: number; coordinates_withheld: number; callsigns: string[]; categories: string[] }
export interface Spectrum { available: boolean; rows: { utc: number; db: number[] }[]; centre_hz?: number | null; rate_hz?: number | null }
export interface Providers { providers: { id: string; available: boolean | null }[] }
