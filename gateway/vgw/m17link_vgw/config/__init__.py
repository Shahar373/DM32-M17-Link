# SPDX-License-Identifier: MIT
"""Gateway configuration: one TOML file, validated by Pydantic, with safe defaults.

Defaults that matter for safety and privacy (see gateway/docs/architecture/SAFETY.md):
* ``radio.backend = "simulator"``: no hardware is touched unless the file names a physical backend;
* ``radio.tx_enabled = false``: a physical backend can never transmit unless the file allows it *and* an
  administrator arms TX at run time (the arming is never persisted, so it does not survive a restart);
* ``location.sharing_enabled = false``: no position leaves the gateway (Telegram live location) until enabled;
* ``telegram.mode = "mock"``: no network call to Telegram; ``live`` needs a token *file* (never the token itself);
* ``server.host = "127.0.0.1"``: the web application listens on loopback; Tailscale is the remote path.

Secrets are never part of this model: only paths to files that hold them.
"""
from __future__ import annotations

import os
import re
import tomllib
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator, StrictBool

CALLSIGN_RE = re.compile(r"^[A-Z0-9/\-.]{1,9}$")
BACKENDS = ("simulator", "pluto", "split_sdr", "dm32", "rsp1b")
# host name [:port] / path. Nothing that could add a source or a directive to the Content-Security-Policy: no wildcard,
# quote, space, semicolon, comma or user name.
TILE_URL_RE = re.compile(r"^https://[A-Za-z0-9](?:[A-Za-z0-9\-]*\.)+[A-Za-z][A-Za-z0-9\-]*(?::\d{1,5})?"
                         r"/[A-Za-z0-9{}/._~?&=%+@:\-]+\Z")
# https://operations.osmfoundation.org/policies/tiles/ : visible attribution, a Referer, browser caching, no bulk download
OSM_TILES = {"id": "osm", "name": "OpenStreetMap", "url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
             "attribution": "\u00a9 OpenStreetMap contributors", "maxzoom": 19, "kind": "streets", "builtin": True}
PHYSICAL_BACKENDS = ("pluto", "split_sdr", "dm32", "rsp1b")


def norm_callsign(v: str) -> str:
    v = (v or "").strip().upper()
    if not CALLSIGN_RE.match(v):
        raise ValueError(f"not a valid M17 callsign: {v!r}")
    return v


class _M(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GatewayCfg(_M):
    callsign: str = "GW0SIM"
    name: str = "M17Link Gateway"
    data_dir: str = "./vgw-data"
    log_dir: str = ""
    # fixed gateway position, used for distance/bearing when the gateway has no GPS of its own
    latitude: float | None = None
    longitude: float | None = None

    _cs = field_validator("callsign")(lambda cls, v: norm_callsign(v))


class FieldCfg(_M):
    """The single field handheld of the initial deployment. ``station`` is the default destination of Telegram text and voice
    (a Telegram route's own ``station`` still wins) and of the web composer when no station is chosen. With a field station
    configured, radio traffic from ANY OTHER callsign is stored and shown in the web UI but is not forwarded to Telegram
    unless ``forward_others`` is true, and it is never treated as the field handheld."""
    station: str = ""
    forward_others: bool = False

    _cs = field_validator("station")(lambda cls, v: norm_callsign(v) if v else "")


class ServerCfg(_M):
    host: str = "127.0.0.1"
    port: int = Field(8480, ge=1, le=65535)
    static_dir: str = ""                 # prebuilt web application; default: gateway/frontend/dist
    max_body_bytes: int = 2_500_000      # voice uploads are the largest bodies (30 s of Opus is ~120 kB)


class PlutoCfg(_M):
    uri: str = "ip:192.168.2.1"
    # AD936x: at least 521 kS/s without the FPGA decimation filters; 1 MS/s keeps the decoder at ~10 % of one core
    sample_rate: int = Field(1_000_000, ge=521_000, le=61_440_000)
    rx_gain_db: float = 40.0
    rx_gain_mode: Literal["manual", "slow_attack", "fast_attack"] = "slow_attack"
    tx_attenuation_db: float = Field(-30.0, le=0.0, ge=-89.75)
    # per-unit corrections, measured by the operator; +3600 Hz was used once on one Pluto: not a default.
    # Sign (SDR handoff G8): rx = + measured RX error (rx_lo = f - lo_offset + rx); tx = - measured TX error
    # (tx_lo = f + tx)
    tx_freq_correction_hz: int = 0
    rx_freq_correction_hz: int = 0
    lo_offset_hz: int = Field(100_000, ge=-1_000_000, le=1_000_000)  # RX tuned below the channel (DC spike)
    # analog RF bandwidth (AD936x, complex): 200 kHz until SDR-PL-04 is measured (sdr/docs/RF_BANDWIDTH_REVIEW.md:
    # a wider filter lets more nearby signals reach the AGC). check-config notes when the channel is near the edge.
    rx_rf_bandwidth_hz: int = Field(200_000, ge=200_000, le=56_000_000)
    tx_rf_bandwidth_hz: int = Field(200_000, ge=200_000, le=56_000_000)
    # IQ memory for one burst (8 bytes per sample): 30 s of voice at 1 MS/s is about 241 MB. A longer burst is
    # refused before anything keys, instead of running the service out of memory (systemd MemoryMax=600M)
    max_tx_iq_mb: int = Field(256, ge=16, le=2048)

    @model_validator(mode="after")
    def _rates(self):
        if abs(self.lo_offset_hz) + 12_500 > self.sample_rate / 2 * 0.8:
            raise ValueError("radio.pluto.lo_offset_hz must leave the 12.5 kHz channel inside 80 % of "
                             "sample_rate / 2")
        return self


class SplitSdrCfg(_M):
    rx_source: Literal["sdrconnect", "soapy", "file", "synthetic"] = "sdrconnect"
    rx_args: str = ""                    # SoapySDR args or the SDRconnect URL
    rx_sample_rate: int = 250_000
    rx_lo_offset_hz: int = 50_000
    rx_gain_db: float | None = None
    rx_ppm: float = 0.0
    rx_file: str = ""                    # for rx_source = "file" (SigMF/raw cf32), offline replay


class Rsp1bCfg(_M):
    """The RX-only backend (``radio.backend = "rsp1b"``): one receive SDR, no transmitter of any kind. The defaults are
    the hardware-verified receive settings (250 kS/s, tuned 50 kHz below the channel)."""
    rx_source: Literal["soapy", "file", "synthetic"] = "soapy"
    rx_args: str = "driver=sdrplay"
    rx_sample_rate: int = Field(250_000, ge=48_000, le=10_000_000)
    rx_lo_offset_hz: int = 50_000
    rx_gain_db: float | None = None      # None: the device's AGC
    rx_ppm: float = 0.0
    rx_file: str = ""                    # for rx_source = "file" (SigMF / raw cf32), offline replay
    # forwarding filters, the same meaning as m17link_sdr's [filters]: nothing goes to Telegram unless its source is
    # listed; destinations / CAN are optional further limits. They also limit which calls are recorded (when not empty).
    # A callsign is NOT authentication: anyone can transmit any callsign.
    allowed_sources: list[str] = []
    allowed_destinations: list[str] = []
    allowed_can: list[int] = []
    voice_record: bool = False           # store received voice calls (opt-in)
    voice_telegram: bool = False         # also send them as Telegram voice messages (opt-in, needs voice_record)
    max_call_s: float = Field(120.0, ge=5, le=125)
    # EXPERIMENTAL HD LIVE / HD DATA reception beside standard M17 (sdr/docs/HD_RECEPTION.md). It costs CPU and never answers
    hd_live: bool = False                # HD LIVE calls, kept like other calls (needs voice_record); playing them needs the IMBE codec here
    hd_data: bool = False                # HD DATA objects, shown on the HD DATA page (needs [hddata] enabled, source = "rsp1b" or "dm32")

    @field_validator("allowed_sources", "allowed_destinations")
    @classmethod
    def _calls(cls, v):
        return [c if c.strip().upper() == "@ALL" else norm_callsign(c) for c in (x.strip().upper() for x in v) if c]

    @model_validator(mode="after")
    def _check(self):
        if abs(self.rx_lo_offset_hz) > self.rx_sample_rate / 2 - 7000:
            raise ValueError("radio.rsp1b.rx_lo_offset_hz puts the channel outside the sampled band")
        if self.hd_live and not self.voice_record:
            raise ValueError("radio.rsp1b.hd_live needs voice_record = true")
        if self.voice_telegram and not self.voice_record:
            raise ValueError("radio.rsp1b.voice_telegram needs voice_record = true")
        return self


class DualCfg(_M):
    """DM32 and RSP1B together (radio.rsp1b_monitor, core/diversity.py)."""
    hold_s: float = Field(2.0, ge=0.2, le=10.0)         # the SDR's copy of a text or report waits this long for the DM32's
    window_s: float = Field(15.0, ge=3.0, le=120.0)     # two copies this far apart may still be one transmission


class Dm32Cfg(_M):
    port: str = "/dev/ttyUSB0"
    baudrate: int = 115200
    lock_dir: str = ""                   # shared M17Link device lock directory; default /run/m17link
    # serial-line discipline (radio/dm32/line.py): the cable's data line is the PTT line, so the gateway never writes
    # while the radio sends on its own, and polls GET_STATUS slowly unless a transmission waits
    idle_status_interval_s: float = Field(10.0, ge=1.0, le=20.0)     # < the radio's 30 s session; firmware handoff: ~20 s keepalive
    pre_tx_status_interval_s: float = Field(0.5, ge=0.25, le=1.5)    # fresh channel report (< 2 s) before TX
    rx_active_status_interval_s: float = Field(2.0, ge=0.5, le=10.0)
    quiet_resume_s: float = Field(0.3, ge=0.1, le=5.0)
    guard_s: float = Field(0.1, ge=0.0, le=2.0)
    # direct digital voice over the cable (docs/post-rc1/DM32_DIRECT_VOICE.md). Both are OFF by default: nothing is received
    # as voice and nothing voice is sent until an operator turns them on (and, for TX, arms the radio on its keypad)
    voice_rx: bool = False               # turn the radio's forwarded M17 voice streams (KISS port 2) into voice messages
    voice_tx: bool = False               # send a Gateway voice message as a host stream (needs radio.tx_enabled and an armed radio)
    voice_idle_close_s: float = Field(1.0, ge=0.5, le=5.0)   # a stream with no frame for this long is closed (no EOS seen)


class RadioCfg(_M):
    backend: Literal["simulator", "pluto", "split_sdr", "dm32", "rsp1b"] = "simulator"
    # SDR receive path (SDR integration contract v1.1): "baseline" = m17link_sdr Decoder (default); "modem" =
    # ModemReceiver with AFC, opt-in until SDR-PL-01..05 pass on hardware. A modem failure falls back to baseline.
    receiver: Literal["baseline", "modem"] = "baseline"
    # ModemReceiver noise-floor estimator, a pass-through of the SDR session's own parameter (floor_estimator): "default"
    # = do not pass one (the SDR default applies); "passband" or "wide" (the original, for an A/B test). The SDR session
    # owns the DSP; the gateway only forwards the name when the installed m17link_sdr supports it.
    floor_estimator: Literal["default", "passband", "wide"] = "default"
    frequency_hz: int = 433_475_000
    can: int = Field(0, ge=0, le=15)
    # physical TX: refused unless true here AND armed at run time by an administrator
    tx_enabled: bool = False
    # arming lapses after this many seconds without a transmission (the firmware's Remote TX lapses after 10 min)
    arm_timeout_s: int = Field(600, ge=30, le=86400)
    max_tx_seconds: float = Field(10.5, gt=0, le=30)     # one packet transmission
    max_voice_tx_seconds: float = Field(31.0, gt=0, le=125)  # one voice transmission (voice.max_seconds + framing)
    min_tx_gap_s: float = Field(1.0, ge=0.1, le=60)
    max_tx_per_hour: int = Field(120, ge=1, le=3600)
    # total time on air in any 60 minutes (a 30 s voice message weighs 30 s, a short text about 0.3 s)
    max_airtime_s_per_hour: float = Field(360.0, gt=0, le=3600)
    channel_clear_timeout_s: float = Field(5.0, ge=0, le=60)
    reconnect_backoff_s: float = Field(2.0, ge=0.1, le=300)
    reconnect_backoff_max_s: float = Field(60.0, ge=1, le=3600)
    # device locks are also taken in these directories when they exist (K17). The default is the Phase 10 gateway's
    # serial lock directory, so the two gateways installed side by side never open the same radio.
    extra_lock_dirs: list[str] = ["/var/lib/m17link-gateway/run"]
    pluto: PlutoCfg = PlutoCfg()
    split_sdr: SplitSdrCfg = SplitSdrCfg()
    dm32: Dm32Cfg = Dm32Cfg()
    rsp1b: Rsp1bCfg = Rsp1bCfg()
    rsp1b_monitor: bool = False          # backend = "dm32" only: [radio.rsp1b] listens too, as a second receiver
    dual: DualCfg = DualCfg()


class ReliableCfg(_M):
    """Reliable addressed messaging, Gateway side (core/reliable.py; contract docs/protocol/RELIABLE_MESSAGING.md,
    section 8). Off by default. SIMULATION only: only a backend that reports ``reliable_owner`` other than "none" takes
    part (today the simulator); the Pluto, split SDR and DM32 backends send plain SMS until their transmit path can
    carry a VD text with a gateway-chosen wire id. Even when on: broadcasts and plain SMS are never acknowledged or
    retried, every transmission (a retry and an acknowledgement too) passes the full TX gate again, and exactly one
    side owns the retries (``reliable_owner`` of the backend)."""
    enabled: bool = False
    # the first acknowledgement window; after transmission n the window is n x this (contract: 6, 12, 18 s). 6 s is the
    # contract's figure for the single-Pluto bridge; do not shorten it without a measured end-to-end figure (PL-16)
    ack_timeout_s: float = Field(6.0, ge=2.0, le=600.0)
    max_attempts: int = Field(3, ge=1, le=3)                      # on-air transmissions per message (contract: 3)
    ack_capable_stations: list[str] = []          # operator-configured capability ("yes", source "config")
    # a station nobody knows anything about: "probe" = one transmission that asks for a receipt and never repeats it
    # (an ack proves the capability: later messages are repeated); "plain" = ordinary SMS until an operator marks it
    unknown_peers: Literal["probe", "plain"] = "probe"
    no_ack_after: int = Field(2, ge=1, le=20)     # consecutive messages without any receipt -> the station is marked "no"
    # a PHYSICAL backend (Pluto, split SDR) takes part only when this is true AND its transmit side is open AND the
    # receiver hands over VD receipts (R-SDR-1). Off: those backends send plain SMS. Turn on only after the lab has
    # validated an acknowledged exchange on the air (docs/hardware/HARDWARE_VALIDATION_MATRIX.md REL-5)
    allow_physical: bool = False
    send_acks: bool = True                        # answer a VD text addressed to the gateway that asks for a receipt
    ack_delay_s: float = Field(0.4, ge=0.0, le=5.0)   # the peer needs this long to turn its radio round (contract: 400 ms+)


class MessagingCfg(_M):
    # one M17 packet holds 823 bytes of data: the SMS type byte + text + NUL, so at most 821 bytes of text
    max_text_bytes: int = Field(800, ge=16, le=821)
    ttl_s: int = Field(3600, ge=60, le=7 * 86400)
    max_attempts: int = Field(3, ge=1, le=10)
    retry_backoff_s: float = Field(15.0, ge=1, le=3600)
    queue_limit: int = Field(200, ge=1, le=10000)
    # share of both hourly TX budgets that only urgent messages may use (normal traffic stops earlier)
    urgent_reserve: float = Field(0.1, ge=0.0, le=0.5)
    dedup_window_s: int = Field(600, ge=1, le=86400)
    # after an unexpected restart queued messages are held until an operator releases them
    hold_queued_after_restart: bool = True
    reliable: ReliableCfg = ReliableCfg()
    quick_messages: list[str] = ["הכול תקין", "חוזר לרכב", "צריך עזרה", "OK", "On my way", "Need assistance"]


class TelegramRoute(_M):
    chat_id: int = 0
    chat_id_file: str = ""       # alternative to chat_id: a file holding the number (kept out of the configuration)
    station: str = ""            # default destination callsign for text from this chat ("" = ask with /send)
    forward_text: bool = True
    forward_voice: bool = True
    forward_location: bool = True
    stations: list[str] = []     # radio -> Telegram: only these stations ([] = all)
    send_stations: list[str] = []   # Telegram -> radio: this chat may write to these stations only ([] = all)
    forward_files: bool = False     # files, both ways, as HD DATA objects (needs [hddata] telegram = true)
    forward_telemetry: bool = False # short battery / radio summaries of the stations' own reports
    telemetry_interval_s: int = Field(900, ge=60, le=86400)       # at most one summary per station in this time


class TelegramCfg(_M):
    enabled: bool = True
    mode: Literal["mock", "live"] = "mock"
    token_file: str = ""                     # live mode only; file readable only by the service user
    poll_timeout_s: int = Field(25, ge=1, le=50)
    allowed_users: list[int] = []            # Telegram user ids allowed to send to the radio
    admin_users: list[int] = []              # may also use admin commands
    routes: list[TelegramRoute] = []
    rate_limit_per_min: int = Field(10, ge=1, le=600)
    status_notifications: bool = True
    max_outbox: int = Field(500, ge=10, le=100000)
    send_attempts: int = Field(5, ge=1, le=20)


class LocationCfg(_M):
    sharing_enabled: bool = False            # Telegram live location: off until the operator enables it
    # the other three switches of contract C13 (docs/fp31/LOCATION_POLICY.md); a change on the settings page is kept and wins
    local_display: StrictBool = True         # coordinates on this gateway's own pages and API
    store_history: StrictBool = False        # a coordinate may be written to disk
    export_coordinates: StrictBool = False   # a coordinate may be in a file that a person takes away
    moving_interval_s: int = Field(15, ge=1)
    stationary_interval_s: int = Field(60, ge=1)
    stale_after_s: int = Field(90, ge=5)
    lost_after_s: int = Field(180, ge=10)
    live_period_s: int = Field(28800, ge=60, le=86400)     # Telegram live_period for each live message
    min_edit_interval_s: int = Field(10, ge=1)
    max_fix_age_s: int = Field(3600, ge=60)                  # older fixes are stored as history, never "current"
    max_future_s: int = Field(300, ge=0)
    # only these stations' positions may ever go to Telegram. []: none on the rsp1b backend, which also sends them only to
    # private chats; on the others, whatever [field] and the routes allow
    telegram_sources: list[str] = []

    @model_validator(mode="after")
    def _order(self):
        if self.lost_after_s <= self.stale_after_s:
            raise ValueError("location.lost_after_s must be greater than stale_after_s")
        return self


class VoiceCfg(_M):
    max_seconds: float = Field(30.0, gt=0, le=120)
    codec_mode: Literal[3200, 1600] = 3200
    ttl_s: int = Field(1800, ge=60, le=86400)
    queue_limit: int = Field(20, ge=1, le=200)
    ffmpeg: str = "ffmpeg"
    max_upload_bytes: int = 2_000_000
    # conversion engine: "builtin" (ffmpeg + Codec 2, as always) or "dv" (Session 4, PR #39: m17link_dv, offline/simulation
    # only until its hardware checks pass). "dv" without m17link_dv falls back to builtin, visibly (GET /api/v1/voice/info)
    engine: Literal["builtin", "dv"] = "builtin"


class OnlineTiles(_M):
    """One online tile provider of the operator's choice. Its terms and any key in the URL are the operator's: every
    signed-in browser sees the URL."""
    id: str = Field(pattern=r"^[a-z0-9-]{1,32}$")
    name: str = Field(min_length=1, max_length=60)
    url: str = Field(max_length=300)
    attribution: str = Field(min_length=1, max_length=200)       # shown on the map
    maxzoom: int = Field(19, ge=1, le=22)
    kind: Literal["streets", "satellite"] = "streets"

    @field_validator("url")
    @classmethod
    def _url(cls, v: str) -> str:
        if not TILE_URL_RE.match(v):
            raise ValueError("a tile URL is https://<host name>/... without {s}, user names or spaces")
        if any(v.count(p) != 1 for p in ("{z}", "{x}", "{y}")):
            raise ValueError("a tile URL has {z}, {x} and {y} once each")
        return v


class MapsCfg(_M):
    """Online street maps, off by default. When on, the browser (never the gateway) fetches tiles, and only after its user
    picks the source: the provider then learns the browser's address and the area shown. The offline map stays underneath."""
    online: bool = False
    osm: bool = True                         # offer OpenStreetMap when online
    online_sources: list[OnlineTiles] = Field([], max_length=8)

    @model_validator(mode="after")
    def _ids(self):
        ids = [s.id for s in self.online_sources]
        if len(set(ids)) != len(ids) or OSM_TILES["id"] in ids:
            raise ValueError(f"maps.online_sources: ids must differ from each other and from {OSM_TILES['id']!r}")
        return self

    def offered(self) -> list[dict]:
        """What GET /api/v1/maps offers; also the only source of the Content-Security-Policy's image hosts."""
        if not self.online:
            return []
        own = [s.model_dump() | {"builtin": False} for s in self.online_sources]
        return ([dict(OSM_TILES)] if self.osm else []) + own

    def csp_origins(self) -> list[str]:
        return list(dict.fromkeys("https://" + s["url"][8:].split("/", 1)[0].lower() for s in self.offered()))


class SecurityCfg(_M):
    auth_required: bool = True
    token_file: str = ""                     # default <data_dir>/tokens.json (hashes only)
    session_ttl_s: int = Field(12 * 3600, ge=300)
    login_attempts_per_min: int = Field(10, ge=1)
    api_rate_per_min: int = Field(600, ge=10)


class RetentionCfg(_M):
    messages_days: int = Field(90, ge=1)
    positions_days: int = Field(30, ge=1)
    events_days: int = Field(14, ge=1)
    voice_days: int = Field(14, ge=1)
    max_db_mb: int = Field(512, ge=16)
    min_free_disk_mb: int = Field(500, ge=50)


class SimStation(_M):
    callsign: str
    name: str = ""
    route: list[tuple[float, float]] = []    # waypoints (lat, lon); empty = stationary near the gateway
    speed_mps: float = 1.4
    battery_pct: float = 95.0
    talkative: float = 1.0                   # relative message rate
    acks: bool = True                        # answers a VD text that asks for a receipt (False: an old radio that never does)

    _cs = field_validator("callsign")(lambda cls, v: norm_callsign(v))


class SimulationCfg(_M):
    seed: int = 17
    time_scale: float = Field(1.0, gt=0, le=100)
    message_interval_s: float = Field(45.0, gt=0)
    position_interval_s: float = Field(15.0, gt=0)
    signal_dbm: float = -85.0
    stations: list[SimStation] = []
    use_modem: bool = False                  # run every burst through the real M17 modem (IQ) - slower, for tests
    internet: bool = True
    ack_probability: float = Field(0.85, ge=0, le=1)   # an addressed station answers a text with an ACK (else lost)
    # apply the physical TX rules (tx_enabled, arming) to the simulator, so arming and autonomous sessions can be
    # tested end to end without hardware (G16). Off: the simulator transmits without arming, as before
    enforce_arming: bool = False
    # SIMULATION: who owns the retries of the simulated radio ("none" shows the unsupported-backend fallback)
    reliable_owner: Literal["gateway", "none"] = "gateway"


class ReturnTelemetryCfg(_M):
    """RC2.3 C4B return telemetry, Gateway -> the ONE configured field handheld (``returntel.py``,
    docs/rc2-3/PHASE_C4B.md). OFF by default. Turning it on grants nothing: every report still needs
    ``radio.tx_enabled``, an armed TX gate, the device's own arming, a clear channel and room in the SHARED hourly
    budgets. The defaults keep a healthy link from ever looking stale on the handheld (stale after 300 s), also when
    one status report is lost."""
    enabled: bool = False
    # 240 s is the ceiling: interval + probe age (~36 s) + scheduler delay must stay below the handheld's 300 s
    status_interval_s: float = Field(120.0, ge=60, le=240)       # GWS1
    position_interval_s: float = Field(600.0, ge=60, le=780)     # D1, only with a Gateway position (handheld: 900 s)
    device_interval_s: float = Field(600.0, ge=60, le=780)       # DT1 (handheld: stale after 900 s)
    change_min_interval_s: float = Field(30.0, ge=10, le=240)    # a changed status is sent at most this often
    startup_delay_s: float = Field(20.0, ge=5, le=600)
    spacing_s: float = Field(5.0, ge=1, le=60)                   # between two return reports
    # a further limit INSIDE the shared budgets (never an extra allowance): the most return reports in any hour
    max_per_hour: int = Field(60, ge=1, le=120)


class TelemetryCfg(_M):
    """RC2.3 C3 field telemetry (docs/rc2-3/PHASE_C3.md). Alerts are LOCAL and mock-only (no Telegram); the
    dead-reckoning overlay is a simulation-only display aid, off in the map unless chosen, and never beyond
    ``prediction_max_s`` (at most 30 s) after the fix."""
    alerts_enabled: bool = False
    # RC2.3 C4: which stations' Legacy Location v1 reports are accepted, the same on the SDR and the DM32 path.
    # "field": only the configured [field] station (when one is configured); "legacy": each path as before C3
    # (SDR: every station; DM32: the field station only). Other stations never feed the field card, field alerts
    # or Telegram forwarding in either mode.
    v1_sources: Literal["field", "legacy"] = "field"
    low_battery_pct: float = Field(20.0, ge=1, le=99)
    stale_after_s: float = Field(600.0, ge=30)
    distance_m: float | None = Field(None, gt=0)
    cooldown_s: float = Field(300.0, ge=0)
    max_per_window: int = Field(10, ge=1)
    window_s: float = Field(600.0, ge=1)
    prediction_max_s: float = Field(30.0, gt=0, le=30)
    return_tx: ReturnTelemetryCfg = ReturnTelemetryCfg()


class AutonomyCfg(_M):
    """G16 autonomous session (docs/architecture/AUTONOMOUS_OPERATION.md). Off by default; even when enabled, a
    session starts only by an administrator's explicit activation, and never on a physical radio
    (txgate.PHYSICAL_AUTONOMY_AUTHORIZED is False: unattended physical transmission is not authorized)."""
    enabled: bool = False
    max_session_h: float = Field(12.0, gt=0, le=24)
    radio_down_s: float = Field(120.0, ge=5, le=3600)            # radio not connected this long ends the session
    max_consecutive_tx_failures: int = Field(3, ge=1, le=50)
    max_airtime_s_per_session: float = Field(1800.0, ge=1, le=86400)   # reached: traffic is held, never dropped
    max_voice_per_hour: int = Field(3, ge=0, le=120)
    voice_admin_only: bool = True
    stop_callsigns: list[str] = []                               # an M17 SMS STOP from these inhibits TX (stop only)
    stop_words: list[str] = ["STOP", "עצור"]
    report_every_min: float = Field(60.0, ge=1, le=1440)          # heartbeat to the Telegram admins
    max_temp_c: float = Field(80.0, ge=40, le=110)
    min_free_disk_mb: float = Field(200.0, ge=0)
    max_clock_jump_s: float = Field(300.0, ge=5)
    check_interval_s: float = Field(1.0, gt=0, le=30)
    # after a restart the session is always ended (the gateway comes back disarmed). Resuming would be a separate,
    # second approval; it is not implemented, so true is refused
    resume_after_reboot: bool = False

    @model_validator(mode="after")
    def _no_resume(self):
        if self.resume_after_reboot:
            raise ValueError("autonomy.resume_after_reboot = true is not implemented (not approved): a restart always "
                             "ends the autonomous session")
        self.stop_callsigns = [c.strip().upper() for c in self.stop_callsigns if c.strip()]
        return self


class HdDataCfg(_M):
    """HD DATA prototype (docs/hd-data/README.md), off by default. ``simulator``: a simulated radio and partner. ``dm32``: over the raw frames of
    the DM32 that the radio backend already uses. It only receives unless ``transmit`` is on, and then it sends only if the radio's firmware can and is
    armed on its own keys, and an administrator armed the gateway. A real radio also needs ``real_transmit``, the operator's written decision."""
    enabled: bool = False
    source: Literal["simulator", "dm32", "rsp1b"] = "simulator"
    partner: str = "N0CALL-2"                                     # the simulated station at the other end
    link: Literal["strong", "medium", "weak", "fading"] = "strong"
    speed: float = Field(1.0, ge=0, le=1000)                      # simulated seconds per second; 0 = as fast as possible
    receipts: bool = True                                         # answer received objects, where sending is possible (each answer is a transmission)
    transmit: bool = False                                        # dm32 only: allow sending; also needs radio.tx_enabled and an armed radio
    real_transmit: bool = False                                   # ... through a REAL radio too. Without it only a simulated one is sent through
    queue_ttl_s: int = Field(1800, ge=60, le=86400)               # dm32 only: an object still waiting after this long is held until the operator releases it
    max_store_mb: int = Field(200, ge=5, le=10000)                # received objects are refused when the store reaches this size
    telegram: bool = False                                        # forward received texts, files and voice to the routes (off: nothing leaves)
    max_file_bytes: int = Field(32768, ge=1, le=65000)

    _cs = field_validator("partner")(lambda cls, v: norm_callsign(v))


class HdLiveCfg(_M):
    """HD LIVE calls (IMBE 4400) over the DM32's own cable (radio/dm32/hdvoice.py). Off by default. Receiving needs only ``enabled``. Sending needs
    ``transmit``, radio.tx_enabled, a radio that its operator set to HD LIVE and armed, and the gateway's arming; through a REAL radio also
    ``real_transmit``, the operator's written decision."""
    enabled: bool = False
    transmit: bool = False
    real_transmit: bool = False
    outbound: Literal["codec2", "imbe_4400"] = "codec2"          # recorded voice (page, Telegram) goes out as M17 voice or as HD LIVE; never swapped


class Config(_M):
    gateway: GatewayCfg = GatewayCfg()
    field: FieldCfg = FieldCfg()
    server: ServerCfg = ServerCfg()
    radio: RadioCfg = RadioCfg()
    messaging: MessagingCfg = MessagingCfg()
    telegram: TelegramCfg = TelegramCfg()
    location: LocationCfg = LocationCfg()
    voice: VoiceCfg = VoiceCfg()
    security: SecurityCfg = SecurityCfg()
    retention: RetentionCfg = RetentionCfg()
    simulation: SimulationCfg = SimulationCfg()
    autonomy: AutonomyCfg = AutonomyCfg()
    telemetry: TelemetryCfg = TelemetryCfg()
    maps: MapsCfg = MapsCfg()
    hddata: HdDataCfg = HdDataCfg()
    hdlive: HdLiveCfg = HdLiveCfg()

    @property
    def simulated(self) -> bool:
        return self.radio.backend == "simulator"

    @property
    def rx_only(self) -> bool:
        return self.radio.backend == "rsp1b"

    @property
    def physical(self) -> bool:
        return self.radio.backend in PHYSICAL_BACKENDS

    @model_validator(mode="after")
    def _checks(self):
        if self.telegram.mode == "live" and not self.telegram.token_file:
            raise ValueError("telegram.mode = 'live' needs telegram.token_file")
        if self.server.host not in ("127.0.0.1", "::1", "localhost") and not self.security.auth_required:
            raise ValueError("security.auth_required can be false only when the server listens on loopback")
        if self.hddata.enabled and self.hddata.source == "simulator" and not self.simulated:
            raise ValueError('hddata.enabled with source = "simulator" needs radio.backend = "simulator"')
        if self.hddata.enabled and self.hddata.source == "dm32" and self.radio.backend != "dm32":
            raise ValueError('hddata.enabled with source = "dm32" needs radio.backend = "dm32"')
        if self.hddata.enabled and self.hddata.source == "rsp1b" and not (self.radio.backend == "rsp1b" and self.radio.rsp1b.hd_data):
            raise ValueError('hddata.enabled with source = "rsp1b" needs radio.backend = "rsp1b" and radio.rsp1b.hd_data = true')
        if self.radio.rsp1b_monitor and self.radio.backend != "dm32":
            raise ValueError('radio.rsp1b_monitor needs radio.backend = "dm32" (the RSP1B alone is backend = "rsp1b")')
        if self.radio.rsp1b.hd_data and not self.hddata.enabled:
            raise ValueError("radio.rsp1b.hd_data needs hddata.enabled = true")
        if self.hddata.enabled and self.hddata.transmit and not (self.hddata.source == "dm32" and self.radio.tx_enabled):
            raise ValueError('hddata.transmit needs hddata.source = "dm32" and radio.tx_enabled = true')
        if self.hddata.real_transmit and not self.hddata.transmit:
            raise ValueError("hddata.real_transmit needs hddata.transmit = true")
        h = self.hdlive
        if h.enabled and self.radio.backend != "dm32":
            raise ValueError('hdlive.enabled needs radio.backend = "dm32" (the RSP1B has radio.rsp1b.hd_live)')
        if h.transmit and not (h.enabled and self.radio.tx_enabled):
            raise ValueError("hdlive.transmit needs hdlive.enabled = true and radio.tx_enabled = true")
        if (h.real_transmit or h.outbound != "codec2") and not h.transmit:
            raise ValueError("hdlive.real_transmit and hdlive.outbound need hdlive.transmit = true")
        if self.rx_only:
            if self.radio.tx_enabled:
                raise ValueError('radio.backend = "rsp1b" is receive-only: radio.tx_enabled must be false')
            if self.autonomy.enabled or self.telemetry.return_tx.enabled or self.messaging.reliable.enabled:
                raise ValueError('radio.backend = "rsp1b" is receive-only: autonomy, telemetry.return_tx and '
                                 "messaging.reliable must be off")
        return self

    def public_dict(self) -> dict:
        """The configuration without anything secret-adjacent (token paths are shown only as set / not set)."""
        d = self.model_dump()
        d["telegram"]["token_file"] = bool(self.telegram.token_file)
        d["security"]["token_file"] = bool(self.security.token_file)
        for r in d["telegram"]["routes"]:
            r["chat_id_file"] = bool(r["chat_id_file"])
        return d


def load(path: str | None, overrides: dict | None = None) -> Config:
    data: dict = {}
    if path:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    if overrides:
        data = _merge(data, overrides)
    cfg = Config.model_validate(data)
    for r in cfg.telegram.routes:
        if r.chat_id_file:
            p = os.path.expanduser(r.chat_id_file)
            try:
                with open(p, encoding="ascii") as fh:
                    r.chat_id = int(fh.read().strip())
            except (OSError, ValueError):
                raise ValueError(f"telegram route: cannot read a chat id (one whole number) from {p}") from None
        if not r.chat_id:
            raise ValueError("telegram route: give chat_id or chat_id_file")
    cfg.gateway.data_dir = os.path.abspath(os.path.expanduser(cfg.gateway.data_dir))
    for sec in (cfg.telegram, cfg.security):
        sec.token_file = os.path.expanduser(sec.token_file)
    return cfg


def _merge(a: dict, b: dict) -> dict:
    out = dict(a)
    for k, v in b.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def default_sim_stations() -> list[SimStation]:
    """Four handhelds walking/driving around a point near Modi'in (the demo area; any area works)."""
    base = (31.8969, 35.0095)

    def ring(dlat, dlon, r, n=8):
        import math
        return [(round(base[0] + dlat + r * math.cos(2 * math.pi * i / n), 6),
                 round(base[1] + dlon + 1.18 * r * math.sin(2 * math.pi * i / n), 6)) for i in range(n)]

    return [
        SimStation(callsign="4X1ABC", name="יוסי / Yossi", route=ring(0.004, 0.003, 0.004), speed_mps=1.5),
        SimStation(callsign="4X5DEF", name="Dana", route=ring(-0.006, 0.006, 0.008), speed_mps=8.0, battery_pct=62),
        SimStation(callsign="4Z4XYZ", name="מיכל / Michal", route=[], battery_pct=31, talkative=0.6),
        SimStation(callsign="4X1QRP", name="Hiker", route=ring(0.010, -0.008, 0.006, 6), speed_mps=1.1,
                   battery_pct=18, talkative=0.4),
    ]
