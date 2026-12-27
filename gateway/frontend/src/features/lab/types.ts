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
  points: { lat: number; lon: number; value: number | null; kind: string; utc: number; why: string | null;
    class: 'observed' | 'interpolated' | 'estimated'; uncertainty_m: number; dt_s: number; accuracy_assumed: boolean }[];
  location: Record<'observed' | 'interpolated' | 'estimated' | 'unlocated', number>; filtered_out: number;
  unlocated_reasons: Record<string, number>; policy: { profile: string; speed_bound_mps: number; max_uncertainty_m: number };
  markers: { lat: number; lon: number; note: string; utc: number }[];
  relative: { distance_m: number; bearing_deg: number | null; cardinal: string | null; stale: boolean } | null;
  withheld_by_privacy: number; unplaced: number; not_stored?: number; position_withheld?: boolean }
export interface LabEvent { utc: number; type: string; link: string; state?: string; latency_s?: number | null; note?: string; from?: string; to?: string;
  count?: number; duration_s?: number }
export interface Events { total: number; events: LabEvent[] }
export interface CompareData { rows: { link: Link; policy: string; frames: Ci | null; messages: Ci | null }[];
  verdicts: { link: Link; metric: 'frames' | 'messages'; verdict: string; policy?: string | null }[]; min_n: number; categories: string[] }
export interface Ranges { checkpoints_km: number[]; field_evidence: boolean;
  metrics: Record<'voice' | 'text' | 'position' | 'recovery', { farthest_met_km: number | null; established: boolean; points: { km: number; state: string }[] }> }
export interface MapPackage { id: string; name: string | null; available: boolean; terms_known: boolean; bounds: number[] | null;
  minzoom: number; maxzoom: number; tiles: number; size_bytes: number | null; attribution: string | null; licence: string | null;
  problem: string | null; description: string | null; file: string }
export interface Offline { packages: MapPackage[]; any_available: boolean }
export interface PackageCheck { problems: string[]; tiles: number; expected: number | null; missing: number | null; full_zoom: number | null; bad_tiles: number }
export interface Report { id: string; from: number | null; to: number | null; categories: string[]; codecs: string[]; warnings: string[];
  counts: Record<string, Record<string, { sent: number; received: number; not_received: number; unknown: number; acknowledged: number;
    duplicate_observations: number; rate: Ci | null; bounds: { lo: number; hi: number; n: number } | null }>>;
  location: Record<string, number>; limits: Record<string, string>;
  voice: Record<string, { availability_proxy: Ci | null; words: Ci | null; frames: Ci | null }> }
export interface Research { available: boolean; provenance: string; commit?: string | null;
  voice?: { scenario: string; algorithm: string; label: string; kind: string; available_in_radios: boolean; frames_right: number | null;
    availability_proxy: number | null; machine_weighted: number | null; recovery_down_s: number | null; switches_per_min: number | null }[];
  text?: { scenario: string; kind: string; link: string; how: string; delivered: number | null; confirmed: number | null; seconds_median: number | null }[] }
export interface Preview { positions_allowed?: boolean; truncated?: boolean; stored?: number; records: number; with_coordinates: number; coordinates_withheld: number; callsigns: string[]; categories: string[] }
export interface Spectrum { available: boolean; rows: { utc: number; db: number[] }[]; centre_hz?: number | null; rate_hz?: number | null }
export interface Providers { providers: { id: string; available: boolean | null }[] }
