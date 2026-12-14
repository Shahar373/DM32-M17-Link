# SPDX-License-Identifier: MIT
"""Home station configuration: one TOML file, checked whole before anything starts (docs/home-station/SYSTEMD.md).

No secret is ever kept in this file. The gateway viewer token (Profile B) lives in a separate 0600 file named by
[gateway] token_file; the Telegram bot token stays where the SDR receiver or the gateway keeps it, and the home station
never reads it. Unknown keys are refused (a typo must not silently fall back to a default).
"""
from __future__ import annotations

import ipaddress
import os
import stat
import tomllib
from dataclasses import asdict, dataclass, field, fields

PROFILES = ("receive-only", "gateway")
ADAPTERS = ("sdr-worker", "simulated", "none")


class ConfigError(ValueError):
    pass


@dataclass
class StationCfg:
    name: str = "M17Link Home Station"
    profile: str = "receive-only"         # receive-only (Profile A, default) | gateway (Profile B)
    data_dir: str = "./home-station-data"
    run_dir: str = ""                     # device lock files (default: <data_dir>/run; systemd: /run/m17link)
    language: str = "en"                  # dashboard default: en | he


@dataclass
class ReceiverCfg:
    adapter: str = "sdr-worker"           # sdr-worker | simulated | none
    sdr_config: str = ""                  # the SDR receiver's own TOML (sdr/m17link_sdr), read by the worker
    sessions_dir: str = ""                # where the worker's session logs go (default: <data_dir>/sessions)
    status_file: str = ""                 # the worker's heartbeat (default: <data_dir>/run/receiver-status.json)
    stale_after_s: float = 10.0           # no heartbeat for this long: the receiver is shown as not responding
    poll_interval_s: float = 1.0


@dataclass
class GatewayLinkCfg:
    url: str = "http://127.0.0.1:8017"    # the existing gateway's REST API (loopback by default)
    token_file: str = ""                  # a VIEWER token of the gateway, mode 0600; never an operator or admin one
    poll_interval_s: float = 2.0
    timeout_s: float = 5.0


@dataclass
class DashboardCfg:
    bind: str = "127.0.0.1"
    port: int = 8020
    allowed_hosts: list[str] = field(default_factory=lambda: ["127.0.0.1", "localhost", "::1"])
    allow_private_bind: bool = False      # binding to a LAN/VPN address needs this set on purpose
    rate_limit_per_min: int = 300
    max_ws_clients: int = 20
    ws_queue: int = 200                   # per WebSocket client; a slower client gets a resync, never blocks others


@dataclass
class AuthCfg:
    token_ttl_hours: float = 168.0        # dashboard tokens expire (7 days by default)
    max_token_ttl_hours: float = 2160.0   # 90 days at most


@dataclass
class RetentionCfg:
    messages_days: int = 365
    events_days: int = 30
    health_days: int = 7
    max_messages: int = 200_000           # oldest non-favourite messages go first beyond this
    health_interval_s: float = 30.0


@dataclass
class DiskCfg:
    warn_pct: float = 85.0
    critical_pct: float = 95.0
    min_free_mb: int = 200                # below this the station stops writing anything but messages


@dataclass
class BackupCfg:
    dir: str = ""                         # default: <data_dir>/backups
    keep: int = 14
    interval_hours: float = 24.0          # 0: only on demand (the systemd timer can do it instead)


@dataclass
class ServicesCfg:
    watch: list[str] = field(default_factory=list)   # systemd units shown on the health page (read only)
    use_systemctl: bool = True


@dataclass
class IntegrationsCfg:
    # Phase 16 IR-8: show received m17link.location.v1 positions in the Station Directory and link to the Station Map.
    # Off by default. Nothing is sent to the map from here: the map reads the receiver's JSONL or its own ingest.
    station_map: bool = False
    station_map_url: str = "http://127.0.0.1:8417/"
    location_fresh_s: int = 900           # a valid fix younger than this is "fresh"; never a missing or typed-in one


@dataclass
class Config:
    station: StationCfg = field(default_factory=StationCfg)
    receiver: ReceiverCfg = field(default_factory=ReceiverCfg)
    gateway: GatewayLinkCfg = field(default_factory=GatewayLinkCfg)
    dashboard: DashboardCfg = field(default_factory=DashboardCfg)
    auth: AuthCfg = field(default_factory=AuthCfg)
    retention: RetentionCfg = field(default_factory=RetentionCfg)
    disk: DiskCfg = field(default_factory=DiskCfg)
    backup: BackupCfg = field(default_factory=BackupCfg)
    services: ServicesCfg = field(default_factory=ServicesCfg)
    integrations: IntegrationsCfg = field(default_factory=IntegrationsCfg)
    path: str = ""

    # derived paths
    def run_dir(self) -> str:
        return self.station.run_dir or os.path.join(self.station.data_dir, "run")

    def sessions_dir(self) -> str:
        return self.receiver.sessions_dir or os.path.join(self.station.data_dir, "sessions")

    def status_file(self) -> str:
        return self.receiver.status_file or os.path.join(self.run_dir(), "receiver-status.json")

    def backup_dir(self) -> str:
        return self.backup.dir or os.path.join(self.station.data_dir, "backups")

    def db_path(self) -> str:
        return os.path.join(self.station.data_dir, "home.sqlite3")

    @property
    def simulated(self) -> bool:
        return self.receiver.adapter == "simulated"

    def public_dict(self) -> dict:
        """What the dashboard, diagnostics and backups may show: no paths of secret files, only whether one is set."""
        d = {f.name: asdict(getattr(self, f.name)) for f in fields(self) if f.name != "path"}
        d["gateway"]["token_file"] = "(set)" if self.gateway.token_file else "(not set)"
        return d


SECTIONS = {f.name: f for f in fields(Config) if f.name != "path"}


def _section(cls, raw: dict, name: str):
    if not isinstance(raw, dict):
        raise ConfigError(f"[{name}] must be a table")
    known = {f.name for f in fields(cls)}
    unknown = set(raw) - known
    if unknown:
        raise ConfigError(f"[{name}]: unknown key(s) {', '.join(sorted(unknown))}")
    obj = cls()
    for k, v in raw.items():
        cur = getattr(obj, k)
        if isinstance(cur, bool):
            if not isinstance(v, bool):
                raise ConfigError(f"[{name}] {k}: expected true or false")
        elif isinstance(cur, int):
            if isinstance(v, bool) or not isinstance(v, int):
                raise ConfigError(f"[{name}] {k}: expected a whole number")
        elif isinstance(cur, float):
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ConfigError(f"[{name}] {k}: expected a number")
            v = float(v)
        elif isinstance(cur, str):
            if not isinstance(v, str):
                raise ConfigError(f"[{name}] {k}: expected text in quotes")
        elif isinstance(cur, list):
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                raise ConfigError(f"[{name}] {k}: expected a list of strings")
        setattr(obj, k, v)
    return obj


def from_dict(raw: dict, path: str = "") -> Config:
    unknown = set(raw) - set(SECTIONS)
    if unknown:
        raise ConfigError(f"unknown section(s) {', '.join(sorted(unknown))}")
    cfg = Config(**{n: _section(f.default_factory().__class__, raw.get(n, {}), n) for n, f in SECTIONS.items()},
                 path=path)
    validate(cfg)
    return cfg


def load(path: str | None) -> Config:
    if not path:
        return from_dict({})
    try:
        with open(path, "rb") as f:
            raw = tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path}: {e}") from None
    except OSError as e:
        raise ConfigError(f"{path}: {e.strerror}") from None
    return from_dict(raw, path)


LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def is_private_bind(addr: str) -> bool:
    """A LAN or VPN address (RFC 1918, CGNAT 100.64/10 as Tailscale uses, IPv6 ULA, link-local). 0.0.0.0 is not."""
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return False
    if ip.is_unspecified or ip.is_loopback:
        return False
    if ip.version == 4 and ip in ipaddress.ip_network("100.64.0.0/10"):
        return True
    return ip.is_private or ip.is_link_local


def validate(c: Config) -> None:
    s = c.station
    if s.profile not in PROFILES:
        raise ConfigError(f"[station] profile: one of {', '.join(PROFILES)}")
    if s.language not in ("en", "he"):
        raise ConfigError("[station] language: en or he")
    if not s.name.strip() or len(s.name) > 64:
        raise ConfigError("[station] name: 1..64 characters")
    if not s.data_dir:
        raise ConfigError("[station] data_dir is required")
    r = c.receiver
    if r.adapter not in ADAPTERS:
        raise ConfigError(f"[receiver] adapter: one of {', '.join(ADAPTERS)}")
    if s.profile == "gateway" and r.adapter == "sdr-worker":
        raise ConfigError("[receiver] adapter sdr-worker belongs to the receive-only profile; with profile = "
                          "\"gateway\" use adapter = \"none\" (the gateway owns the radio) or \"simulated\"")
    if not 0.1 <= r.poll_interval_s <= 60 or not 1 <= r.stale_after_s <= 3600:
        raise ConfigError("[receiver] poll_interval_s 0.1..60, stale_after_s 1..3600")
    g = c.gateway
    if s.profile == "gateway":
        if not g.url.startswith(("http://", "https://")):
            raise ConfigError("[gateway] url: http://host:port of the gateway API")
        if not 0.5 <= g.poll_interval_s <= 300 or not 0.5 <= g.timeout_s <= 60:
            raise ConfigError("[gateway] poll_interval_s 0.5..300, timeout_s 0.5..60")
    d = c.dashboard
    if d.bind not in LOOPBACK:
        if d.bind in ("0.0.0.0", "::"):
            raise ConfigError("[dashboard] bind: listening on every interface is refused; give the one private "
                              "address to listen on (e.g. the Tailscale 100.x address), see SECURITY.md")
        if not is_private_bind(d.bind):
            raise ConfigError(f"[dashboard] bind {d.bind}: only loopback or a private (LAN/VPN) address")
        if not d.allow_private_bind:
            raise ConfigError(f"[dashboard] bind {d.bind}: set allow_private_bind = true on purpose (SECURITY.md)")
        if d.bind not in d.allowed_hosts:
            raise ConfigError(f"[dashboard] allowed_hosts must include the bind address {d.bind}")
    if not 1 <= d.port <= 65535:
        raise ConfigError("[dashboard] port: 1..65535")
    if not d.allowed_hosts or any(not h or "/" in h or " " in h for h in d.allowed_hosts):
        raise ConfigError("[dashboard] allowed_hosts: host names or addresses, no wildcards or paths")
    if "*" in "".join(d.allowed_hosts):
        raise ConfigError("[dashboard] allowed_hosts: wildcards are refused")
    if not 1 <= d.max_ws_clients <= 500 or not 10 <= d.ws_queue <= 10000 or not 10 <= d.rate_limit_per_min:
        raise ConfigError("[dashboard] max_ws_clients 1..500, ws_queue 10..10000, rate_limit_per_min >= 10")
    a = c.auth
    if not 0.05 <= a.token_ttl_hours <= a.max_token_ttl_hours <= 24 * 366:
        raise ConfigError("[auth] 0.05 <= token_ttl_hours <= max_token_ttl_hours <= 8784")
    rt = c.retention
    if rt.messages_days < 1 or rt.events_days < 1 or rt.health_days < 1 or rt.max_messages < 100:
        raise ConfigError("[retention] days >= 1, max_messages >= 100")
    if rt.health_interval_s < 5:
        raise ConfigError("[retention] health_interval_s >= 5 (SD cards: no high-rate writes)")
    k = c.disk
    if not 50 <= k.warn_pct < k.critical_pct <= 99.5 or k.min_free_mb < 10:
        raise ConfigError("[disk] 50 <= warn_pct < critical_pct <= 99.5, min_free_mb >= 10")
    b = c.backup
    if not 1 <= b.keep <= 365 or b.interval_hours < 0:
        raise ConfigError("[backup] keep 1..365, interval_hours >= 0")
    for u in c.services.watch:
        if not u.replace("-", "").replace("_", "").replace(".", "").replace("@", "").isalnum():
            raise ConfigError(f"[services] watch: {u!r} is not a systemd unit name")
    ig = c.integrations
    u = ig.station_map_url
    if not (u.startswith("http://") or u.startswith("https://")) or "@" in u.split("/", 3)[2] or " " in u:
        raise ConfigError("[integrations] station_map_url: an http(s) URL without credentials")
    if not 60 <= ig.location_fresh_s <= 86400:
        raise ConfigError("[integrations] location_fresh_s: 60..86400")


def read_secret_file(path: str) -> str:
    """A secret from a file only its owner can read: refuses group or world access, never logs the value."""
    st = os.stat(path)
    if os.name == "posix":
        if st.st_mode & (stat.S_IRWXG | stat.S_IRWXO):
            raise ConfigError(f"{path}: readable by others (chmod 600 it)")
        if st.st_uid != os.geteuid():
            raise ConfigError(f"{path}: not owned by the service user")
    with open(path, encoding="utf-8") as f:
        s = f.read().strip()
    if not s:
        raise ConfigError(f"{path}: empty")
    return s


EXAMPLE = """\
# M17Link Home Station (docs/home-station/RASPBERRY_PI_INSTALL.md). No secrets are kept in this file.
[station]
name = "M17Link Home Station"
profile = "receive-only"          # receive-only (SDR, default) | gateway (DM32 through the existing gateway)
data_dir = "/var/lib/m17link-home"
run_dir = "/run/m17link"          # device lock files shared with the receiver worker
language = "en"                   # en | he

[receiver]
adapter = "sdr-worker"            # sdr-worker (Profile A) | none (Profile B) | simulated (development only)
sdr_config = "/etc/m17link-home/sdr_rx.toml"
sessions_dir = "/var/lib/m17link-home/sessions"
status_file = "/run/m17link/receiver-status.json"

[gateway]                          # Profile B only
url = "http://127.0.0.1:8017"
# token_file = "/etc/m17link-home/gateway-viewer.token"   # a VIEWER token (m17link-gateway token create NAME viewer)

[dashboard]
bind = "127.0.0.1"                # loopback only; see TAILSCALE.md for private remote access
port = 8020
allowed_hosts = ["127.0.0.1", "localhost", "::1"]

[auth]
token_ttl_hours = 168

[retention]
messages_days = 365
events_days = 30
health_days = 7

[disk]
warn_pct = 85
critical_pct = 95
min_free_mb = 200

[backup]
dir = "/var/lib/m17link-home/backups"
keep = 14
interval_hours = 0                # the systemd timer m17link-home-backup.timer takes the daily backup

[services]
watch = ["m17link-home.service", "m17link-home-receiver.service"]

[integrations]
station_map = false               # show received positions (m17link.location.v1) and link to the Station Map
station_map_url = "http://127.0.0.1:8417/"
location_fresh_s = 900            # a valid fix younger than this is shown as fresh
"""
