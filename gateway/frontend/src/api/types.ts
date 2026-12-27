// SPDX-License-Identifier: MIT
// Shapes of the gateway API (/api/v1) as the backend returns them. Optional fields are optional because older or
// other backends may omit them; the UI never fills a missing value with an invented one.

export type Role = 'admin' | 'viewer';
export interface Me { name: string; role: Role; csrf: string | null; auth_required: boolean }

export interface Alert { level: 'info' | 'warning' | 'error' | 'critical' | string; code: string; text: string }

export interface TxGate {
  physical: boolean; tx_enabled: boolean; armed: boolean; armed_by?: string; arm_remaining_s: number | null;
  inhibited: boolean; tx_last_hour?: number; max_tx_per_hour?: number;
  needs_arming?: boolean; autonomous?: boolean; autonomous_remaining_s?: number | null;
}
/** What the radio itself said to the last stop request. Only `confirmed` means that the radio answered and is not armed. */
export interface RadioStop {
  id: number; kind: 'disarm' | 'abort' | string; reason: string; by: string; state: 'pending' | 'confirmed' | 'unconfirmed' | 'not_connected' | string;
  why: string; detail: string; asked_at: number; ended_at: number | null; after_s: number | null; attempts: number; link_lost: boolean;
  packet: 'none' | 'taken_back' | 'ended' | 'may_still_go' | string; packet_until: number | null;
}
export interface TxCheck { allowed: boolean; reason: string; detail: string }
export interface OnAir { ref?: string; kind?: string; dst?: string; airtime_s?: number; started?: number }

export interface Status {
  text_max?: number;
  gateway: { name: string; callsign: string; version: string; started: number; host: string };
  radio: { backend: string; state: string; physical: boolean; simulated: boolean; rx_only?: boolean; tx: TxGate; tx_check: TxCheck; stop?: RadioStop | null;
    on_air: OnAir | null; lease?: { state: string; owner: string | null; generation: number } };
  internet: string; telegram: string; telegram_simulated: boolean; location_sharing: boolean; location_notice?: boolean;
  location_policy?: Record<LocationSwitch, boolean>;
  queue: { messages: number; voice: number; radio: number; held: number };
  stations_active: number; alerts: Alert[]; at: number;
  autonomy?: { enabled: boolean; active: boolean; remaining_min: number | null };
  hddata?: { enabled: boolean; receive_only: boolean };
}

export interface HdTransfer {
  id: number; object_id: number; peer: string; kind: string; title?: string; bytes: number; mcs: number; state: string; reason: string; blocked: string; final: boolean;
  frames: number; confirmed: number; bytes_confirmed: number; percent: number; block: number; blocks: number; rate_bps: number; air_s: number;
  can_resume: boolean; can_send_again: boolean; created: number; updated: number; bursts?: number; repeats?: number;
  stage?: string; missing?: number[]; eta_s?: number | null;
}
export interface HdReceived {
  id: number; object_id: number; from: string; kind: string; bytes: number; created: number; received: number; copies: number;
  value: { text?: string; name?: string; codec?: string; duration_s?: number; latitude?: number; longitude?: number; altitude_m?: number | null;
    fix_time?: number | null; position_source?: string; battery_pct?: number | null; battery_mv?: number | null; satellites?: number | null;
    rssi_dbm?: number | null; gps?: string | null; uptime_s?: number | null };
}
export interface LiveCall { id: number; path: string; src: string; dst: string; codec: string; simulated: boolean; at: number; problem: string; seconds?: number }
export interface AudioInfo {
  live: { listeners: number; calls: LiveCall[]; stats: Record<string, number> };
  ptt: { available: boolean; reason: string; now?: string; codecs: string[]; max_seconds: number; active: { dst: string; by: string } | null; stats: Record<string, number>; simulated: boolean };
}
export interface ProtocolRow { id: string; rx: { state: string; why: string }; tx: { state: string; why: string } }
interface Path4 { heard: number; delivered: number; duplicates: number; only_here: number }
export interface Receivers {
  primary: { path: string; state: string; receive_only: boolean; released: boolean; counters: Record<string, number> };
  monitor: { state: string; released: boolean; last_error: string; health?: { counters?: Record<string, number> } } | null;
  diversity: { dm32: Path4; rsp1b: Path4; both: number; voice_choice: Record<string, number>; waiting: number } | null;
}
export interface HdData {
  info: { stage: string; source: string; simulated: boolean; real_transmission?: boolean; enabled: boolean; running: boolean; reason: string; max_file_bytes: number;
    max_voice_s: number; voice_codecs: Record<string, boolean>; tx: { possible: boolean; problem: string; locked: boolean };
    stored_bytes: number; max_store_bytes: number };
  me?: string; partner?: string; link?: string; links?: string[]; receive_only?: boolean; receipts?: boolean;
  transfers: HdTransfer[]; received: HdReceived[];
  receiving?: { peer: string; bytes: number; held: number; percent: number; age_s: number }[];
  radio?: { state: string; problem: string; rx_bursts: number; rx_gaps: number; bad_messages: number; radio_restarts: number };
}

export interface AutonomyTerms {
  callsign: string; frequency_hz: number; backend: string; physical: boolean; simulated: boolean;
  max_session_h: number; max_tx_per_hour: number; max_airtime_s_per_hour: number; max_airtime_s_per_session: number;
  max_voice_per_hour: number; voice_admin_only: boolean; radio_down_s: number; max_consecutive_tx_failures: number;
  max_temp_c: number; stop_callsigns: string[]; report_every_min: number; resume_after_reboot: boolean; digest: string;
}
export interface AutonomySession {
  id: string; by: string; source: string; started_at: number; ends_at: number; remaining_s: number; hours: number;
  tx: number; tx_failed: number; airtime_s: number; voice: number; max_airtime_s: number;
}
export interface AutonomyStatus {
  enabled: boolean; available: boolean; unavailable_reason: string; unavailable_detail: string;
  physical_authorized: boolean; simulated: boolean; active: boolean; session?: AutonomySession;
  last: { end_reason: string; ended_at: number; ended_by: string | null; detail: string | null; tx: number;
    airtime_s: number; held: number } | null;
  terms: AutonomyTerms;
}

export interface Metrics {
  at: number; host: string; machine?: string; cpu_pct: number | null; process_cpu_pct: number | null;
  mem_used_pct: number | null; mem_total_mb?: number; rss_mb: number | null; temp_c: number | null;
  disk: { free_mb: number; total_mb: number; used_pct: number } | null; uptime_s: number | null;
  service_uptime_s: number | null; load?: number[]; throttled?: unknown; is_raspberry_pi: boolean;
  db_mb?: number; queue_depth?: number; ws_subscribers?: number;
}

export type MsgState = 'CREATED' | 'QUEUED' | 'TRANSMITTING' | 'TRANSMITTED' | 'ACKNOWLEDGED' | 'FAILED' |
  'EXPIRED' | 'CANCELLED' | 'DELIVERY_UNKNOWN' | 'RECEIVED' | 'CONVERTING';

export interface Message {
  id: string; direction: 'in' | 'out'; station_id: string; origin: string; text: string; state: MsgState;
  created_at: number; updated_at: number; expires_at: number | null; attempts: number; max_attempts: number;
  next_attempt_at: number | null; held: boolean; author: string; rssi_dbm: number | null; snr_db: number | null;
  error: string; evidence: Record<string, unknown>; simulated: boolean;
  history?: { at: number; state: string; detail: string }[];
}

export interface Conversation { station_id: string; n: number; last_at: number; problems: number;
  last: { text: string; direction: 'in' | 'out'; state: MsgState } }

export interface Position {
  lat: number; lon: number; alt_m: number | null; speed_mps: number | null; course_deg: number | null;
  accuracy_m: number | null; time: number; time_iso: string; rx_time?: number; fix_time?: number; fix_known: boolean;
  battery_pct?: number | null; rssi_dbm?: number | null; snr_db?: number | null; source?: string; simulated?: boolean;
  out_of_order?: boolean; age_s?: number | null; age_at_least?: boolean; clock_ahead?: boolean; status?: PosStatus; distance_m?: number | null; bearing_deg?: number | null;
}
export type PosStatus = 'valid' | 'stale' | 'lost' | 'missing';

export interface StationPos {
  station_id: string; callsign: string; display_name: string; position: Position | null; status: PosStatus;
  no_fix_since: number | null; battery_pct: number | null; last_seen: number | null; rssi_dbm: number | null;
  snr_db: number | null; simulated: boolean;
  /** the station's own location switch is off, and nothing came since: what was stored is not shown */ position_withheld?: boolean;
  /** said only when it is off */ allow_location?: false;
}
export interface Positions {
  stations: StationPos[]; gateway: { lat: number; lon: number; source?: string } | null;
  thresholds: { stale_after_s: number; lost_after_s: number }; bounds: { a: number | null; b: number | null; n: number };
  counters?: Record<string, number>;
}

export interface Station {
  id: string; callsign: string; display_name: string; first_seen: number | null; last_seen: number | null;
  last_rx_kind?: string; battery_pct: number | null; battery_at?: number | null; rssi_dbm: number | null;
  snr_db: number | null; link_at?: number | null; rssi_basis?: string | null; allow_tx: boolean; allow_telegram: boolean; allow_location: boolean;
  notes: string; simulated: boolean; last_message_at?: number | null; position: Position | null;
  position_status?: PosStatus;
  messages?: Message[]; voice?: VoiceItem[]; activity?: { kind: string; at: number; direction: string; state: string }[];
}

export interface VoiceItem {
  id: string; direction: 'in' | 'out'; station_id: string; origin: string; state: MsgState; created_at: number;
  codec?: string | null; protocol?: string; dst?: string | null; receiver?: string | null;
  updated_at: number; expires_at: number | null; duration_s: number | null; codec_mode: number | null;
  frames?: number; peaks: number[]; author: string; held: boolean; error: string; simulated: boolean;
  attempts?: number; has_audio: boolean; tg_chat_id?: number | null;
  evidence?: Record<string, unknown>;
  loss?: { measured_frames: number | null; inferred_frames: number | null; lead_missing_frames: number | null; tail_unknown: boolean;
    metadata_valid: boolean; clamped_frames: number; untrusted_frames: number; basis: string | null } | null;
}
export interface DataOnlyItem { ref: string; direction: 'in' | 'out'; peer: string; bytes: number; confirmed: boolean; state: string;
  level: string | null; fragments: number; done: number; attempts: number; reason: string; created_at: number; updated_at: number;
  simulated: boolean; ack: 'pending' | 'received' | 'missing' | 'rejected' | 'none'; route: Record<string, unknown> }
export interface DataOnlyList { info: { stage: string; transport: boolean; note: string; can_simulate: boolean; max_bytes: number;
  states: string[]; levels: string[] }; items: DataOnlyItem[] }
export interface VoiceInfo { imbe?: boolean; hd_live?: string; outbound?: string; imbe_problem?: string; engine?: { requested: string; active: string; note: string }; codec2: boolean; codec2_problem?: string; ffmpeg: boolean; mode: number; max_seconds: number;
  ttl_s?: number }

export interface Capabilities { [k: string]: boolean | number[] | undefined; simulated?: boolean }
export interface SchedQueueItem { ref: string; kind: string; dst?: string; airtime_s?: number; queued_at?: number;
  [k: string]: unknown }
export interface Scheduler {
  depth: number; on_air: OnAir | null; stats: Record<string, number>; last_result: { ref: string; ok: boolean;
    detail: string; at: number; airtime_s?: number; evidence?: string } | null;
  queue: SchedQueueItem[]; limits: { max_tx_seconds: number; max_voice_seconds: number; min_gap_s: number };
}
export interface RadioHealth { state: string; since?: number; last_error?: string; counters: Record<string, number>;
  channel_busy?: boolean | null; config?: Record<string, number | null>; world?: SimWorld; modem?: Record<string, unknown>;
  signal?: Record<string, number | null> }
export interface Radio {
  identity: { backend: string; physical: boolean; model: string; serial: string; firmware: string; driver: string;
    detail?: Record<string, unknown> };
  capabilities: Capabilities; health: RadioHealth; physical: boolean; kind: string; gate: TxGate; tx_check: TxCheck; stop?: RadioStop | null;
  scheduler: Scheduler; configured_backend: string; frequency_hz: number | null; can?: number;
  device_ready: [boolean, string]; available_backends: { kind: string; physical: boolean }[];
}

export interface SimStation { callsign: string; name: string; lat: number; lon: number; battery_pct: number;
  speed_mps: number; gps_ok: boolean; heard: number }
export interface SimWorld { connected: boolean; internet: boolean; time_scale: number; counters: Record<string, number>;
  stations: SimStation[]; auto_traffic?: boolean }

export interface OutboxItem { id: string; chat_id: number; kind: string; ref: string; state: string; attempts: number;
  created_at: number; updated_at: number; error: string; tg_message_id: number | null }
export interface LiveEntry { station_id: string; chat_id: number; message_id: number; started_at: number;
  expires_at: number; last_edit_at: number | null; last_lat?: number | null; last_lon?: number | null; state: string;
  error: string }
export interface Telegram {
  health: { state: string; since?: number; mode?: string; enabled?: boolean; simulated?: boolean; last_ok?: number | null;
    last_error?: string; bot?: string; outbox?: Record<string, number>; counters?: Record<string, number> };
  config: { enabled: boolean; mode: string; token_configured: boolean; allowed_users: number[]; admin_users: number[];
    routes: { chat_id: number; station: string; forward_text: boolean; forward_voice: boolean;
      forward_location: boolean; forward_files?: boolean; forward_telemetry?: boolean; send_stations?: string[]; stations: string[] }[]; rate_limit_per_min: number; status_notifications: boolean };
  live_location: { enabled: boolean; counters: Record<string, number>; live: number } | null;
  live_entries: LiveEntry[]; outbox: OutboxItem[];
}

export interface NetIface { name: string; kind: string; state: string; mac?: string; driver: string | null;
  addresses: (string | { addr?: string; address?: string; family?: string })[]; rx_bytes: number | null;
  tx_bytes: number | null; [k: string]: unknown }
export interface Network {
  internet: boolean | null; latency_ms: number | null; last_check: number | null; simulated: boolean;
  interfaces: NetIface[]; cellular: Record<string, unknown>[]; tailscale: Record<string, unknown>;
  changes?: { at: number; ok: boolean }[]; history: { at: number; target: string; ok: number; latency_ms: number | null }[];
}

export interface EventRow { id?: number; at: number; level: string; kind: string; message: string; data?: string }
export interface MetricRow { at: number; cpu_pct: number | null; mem_pct: number | null; temp_c: number | null;
  disk_free_mb: number | null; rss_mb: number | null; db_mb: number | null; queue_depth: number | null }

export interface Recovery { messages: { delivery_unknown: number; held: number };
  voice: { delivery_unknown: number; held: number; failed_conversion: number }; telegram_uncertain: number;
  database_recovered_from: string | null; previous_clean_stop: boolean }

export interface Dashboard {
  status: Status; metrics: Metrics; last_message: Message | null; last_position: StationPos | null;
  positions: StationPos[]; scheduler: Scheduler; recent: EventRow[];
  network: { internet: boolean | null; latency_ms: number | null; simulated: boolean }; recovery: Recovery;
  /** outgoing items in DELIVERY_UNKNOWN now (not only since the last start); absent from an older gateway */
  unknown?: { messages: number; voice: number };
}

/** GET /readiness: separate answers that are never combined into one "connected". */
export interface Readiness {
  ready: boolean; web: { ok: boolean; uptime_s: number }; at: number;
  radio: { backend: string; state: string; link_ok: boolean; simulated: boolean; detail: string };
  receive: { basis: 'iq' | 'kiss' | 'none'; ok: boolean; age_s: number | null; max_age_s: number | null };
  heard?: { station: string; at: number; age_s: number } | null;
  tx: { enabled: boolean; ready: boolean; why: string };
}

export interface Diagnostics { receivers?: Receivers; audio: AudioInfo; hddata?: Record<string, unknown>;
  events: EventRow[]; radio: RadioHealth; scheduler: Scheduler; messages: Record<string, number>;
  voice: Record<string, number>; location: Record<string, number>; telegram: Record<string, unknown> | null;
  bus: { published: number; subscribers: number }; database: { schema: number; size_mb: number;
    recovered_from: string | null }; recovery: Recovery;
}

/** Online tiles offered by the gateway ([maps] online = true; off by default): see gateway/docs/CONTROL_CENTER.md. */
export interface OnlineSource { id: string; name: string; url: string; attribution: string; maxzoom?: number;
  kind?: string; builtin?: boolean }
export interface Maps { sources: MapSource[]; default: string | null; online_sources?: OnlineSource[] }

export interface MapSource { id: string; name: string; format: string; minzoom: number; maxzoom: number;
  bounds: number[] | null; center: number[] | null; attribution?: string; description?: string; available: boolean;
  reason?: string; full_zoom?: number | null }

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Config = Record<string, any>;
export type LocationSwitch = 'local_display' | 'store_history' | 'external_sharing' | 'export_coordinates';
export type LocationState = Record<LocationSwitch, boolean> & { kept_points: number; kept_until: number | null; retention_days: number; notice: boolean };
export interface SettingsResp { config: Config; runtime: { location_sharing: boolean } }

export interface WsEvent { seq: number; ts: number; type: string; data: any; dropped?: number } // eslint-disable-line

// RC2.2 telemetry (experimental): every value says whether it is available, and why not when it is not
export interface TmValue<T = number> {
  available: boolean; value: T | null; unit: string | null; provenance?: string | null; reason?: string;
  [extra: string]: unknown;
}
export interface TelemetryCard {
  schema: string; station_id: string; now: number; simulated: boolean; reports: number;
  gateway: { lat: number; lon: number; source: string } | null;
  distance_m: TmValue; bearing_deg: TmValue & { cardinal?: string | null }; altitude_diff_m: TmValue;
  movement: TmValue<string>; speed_mps: TmValue; course_deg: TmValue; altitude_m: TmValue;
  cumulative_distance_m: TmValue & { points?: number; jitter?: number; out_of_order?: number; outliers?: number; time_basis?: string };
  last_rx_time: TmValue; report_age_s: TmValue; fix_time: TmValue; fix_age_s: TmValue;
  position_status: TmValue<string> & { basis?: string | null }; no_fix_since: TmValue;
  rssi_dbm: TmValue; snr_db: TmValue; accuracy_m: TmValue; satellites: TmValue; battery_pct: TmValue;
  protocol: string | null;
  // RC2.3 C3 (Directed Location D1, Directed Device Telemetry DT1); absent from an older gateway
  callsign?: string; field_station?: boolean; station_name?: TmValue<string>; last_comm_time?: TmValue;
  fix_time_kind?: string | null; fix_type?: TmValue<string>; telemetry_age_s?: TmValue; battery_mv?: TmValue;
  gps_state?: TmValue<string>; tx_power?: TmValue<string>; uptime_s?: TmValue; remote_rssi_dbm?: TmValue;
}
export interface FieldOverview extends Partial<Omit<TelemetryCard, 'station_id'>> { configured: boolean; station_id: string | null }
export interface TelemetryPoint {
  t: number; time_basis: string; rx_time: number; lat: number; lon: number; in_track: boolean;
  distance_m: number | null; cumulative_m: number | null; rssi_dbm: number | null; snr_db: number | null;
  speed_mps: number | null; altitude_m: number | null; position_age_at_rx_s: number | null; battery_pct: number | null;
  message_id: string | null; fix_time_bound?: 'upper' | null; position_age_bound?: 'lower' | null;
}
export interface TelemetryHistory {
  schema: string; station_id: string; points: TelemetryPoint[]; /** said only when it is off */ allow_location?: false;
  summary: { points_used: number; out_of_order: number; jitter: number; outliers: number; distance_m: number; movement: string };
}
/** RC2.2 simulation-only estimate (dead reckoning): never a measurement, never stored */
export interface PredictedPosition {
  available: boolean; estimated: true; measurement: false; label: string; reason?: string;
  lat?: number; lon?: number; dt_s?: number; horizon_s: number; radius_m?: number; accuracy_assumed?: boolean;
  from?: { lat: number; lon: number; fix_time: number | null; message_id: string | null };
}

export interface LinkQualityMap {
  type: 'FeatureCollection'; coverage_inferred: false; refused_without_measurement: number;
  features: { geometry: { coordinates: [number, number] }; properties: { message_id: string; time_utc: string; rssi_dbm: number | null; snr_db: number | null; provenance: string } }[];
}

/** GET /stations/{id}/telemetry/reports: the accepted Location v1 / D1 / DT1 reports, newest first. */
export interface Rc23Report {
  id: number; rx_time: number; src: string; dst: string; path: string; kind: 'v1' | 'd1' | 'dt1'; simulated: number;
  local_rssi_dbm: number | null; local_snr_db: number | null; local_level_dbfs: number | null;
  local_rssi_basis?: string | null; remote_rssi_dbm: number | null; remote_rssi_scope: string | null;
  fix_age_s: number | null; fields: Record<string, unknown>;
}
export interface Rc23Reports { station_id: string; reports: Rc23Report[] }
/** GET /telemetry/rc23: counters since the gateway process started. */
export interface Rc23Stats {
  own: string; field_station: string | null; counters: Record<string, number>; rejected: Record<string, number>;
  recent_rejects: { at: number; src: string; dst: string; path: string; kind: string | null; reason: string; detail: string }[];
}

/** GET /operations (core/operations.py): the operator's view. An unknown value is 'unknown' or null, never zero. */
export interface Operations {
  radios: { id: 'vehicle' | 'field'; callsign: string; kind: string; state: string | null; heard_age_s: number | null;
    position_status: 'valid' | 'stale' | 'lost' | 'missing' | null; position_age_s: number | null }[];
  role: { requested: string; effective: 'handheld' | 'gateway' | 'terminal' | 'unknown'; source: string;
    evidence: { host_session: boolean; host_role_declared: boolean; callsign_match: boolean | null } };
  link_mode: { requested: string; effective: string; reason: string; voice: string; data: string };
  tx_refusal: { code: string; detail: string } | null;
  ptt_priority: { policy: string; immediate_during_host_tx: boolean; hardware_verified: boolean };
  pending: Record<'messages' | 'voice', { queued: number; held: number; unknown: number }>;
  at: number;
}
