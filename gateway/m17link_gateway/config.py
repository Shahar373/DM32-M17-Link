# SPDX-License-Identifier: MIT
"""Gateway configuration: one TOML file, checked whole at start-up. Secrets never live in it: the Telegram token is
read from a separate file that only the service user may read (see SECURITY.md)."""
from __future__ import annotations

import os
import stat
import sys
from dataclasses import asdict, dataclass, field, fields

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - Python 3.10 and older are not supported targets
    tomllib = None


class ConfigError(ValueError):
    pass


@dataclass
class GatewayCfg:
    name: str = "m17link-gateway"
    callsign: str = "N0GW"              # the gateway radio's own callsign (the radio decides what goes on air)
    data_dir: str = "./gateway-data"
    tag: str = "GW"                     # prefix on texts the gateway relays from other channels


@dataclass
class RadioCfg:
    transport: str = "simulation"       # simulation | serial | tcp
    port: str = ""                      # serial: /dev/serial/by-id/... (stable name); tcp: host:port
    baudrate: int = 115200
    status_interval_s: float = 0.25
    reconnect_backoff_s: float = 1.0
    info_timeout_s: float = 1.0
    request_arm: bool = False           # ask the radio to show its Host TX question when an authorized message waits
    lock_dir: str = ""                  # serial lock files (default: <data_dir>/run)
    view_url: str = ""                  # the radio's HTTP debug view (read only), e.g. http://12.0.0.1; "" = none
    view_interval_s: float = 5.0


@dataclass
class AuthorizationCfg:
    mode: str = "manual"                # manual | simulated-auto (refused unless the radio is simulated)
    receipts_need_approval: bool = True


@dataclass
class MessagesCfg:
    max_text_bytes: int = 80            # the VD text capacity (m17link.vdata.TEXT_MAX)
    default_ttl_s: int = 24 * 3600
    queue_limit: int = 500              # messages waiting anywhere before the radio
    per_destination_limit: int = 50
    receipt: bool = True                # ask the remote station for a receipt
    dedup_window_s: int = 600


@dataclass
class ApiCfg:
    bind: str = "127.0.0.1"
    port: int = 8017
    rate_limit_per_min: int = 240
    allow_public_bind: bool = False     # binding to anything but loopback needs this set on purpose
    # Phase 16 IR-3: the Host header must name one of these (DNS rebinding), and a browser Origin too
    allowed_hosts: list = field(default_factory=lambda: ["127.0.0.1", "localhost", "::1"])
    # Phase 16 IR-2: lifetime of new tokens (0 = no expiry) and the longest that `token create --ttl-days` allows
    token_ttl_days: int = 90
    token_max_ttl_days: int = 365


@dataclass
class TelegramCfg:
    enabled: bool = False
    mode: str = "mock"                  # mock | bot
    token_file: str = ""                # bot mode only: a file with the token, mode 0600, owned by the service user
    allowed_users: list[int] = field(default_factory=list)     # numeric Telegram user ids
    admins: list[int] = field(default_factory=list)
    readonly: list[int] = field(default_factory=list)
    rate_limit_per_min: int = 20
    notify_users: list[int] = field(default_factory=list)      # who receives radio traffic (default: admins)
    poll_timeout_s: int = 25


@dataclass
class RetentionCfg:
    telemetry_days: int = 7
    events_days: int = 30
    messages_days: int = 365
    link_metrics_max_rows: int = 200_000
    telemetry_interval_s: float = 30.0  # SD cards: no high-rate writes


@dataclass
class LocationCfg:
    """The location switches (contract C13). This compatibility gateway has no page for them: the file is the opt-in."""
    local_display: bool = True
    store_history: bool = False             # off: the newest position of each station is in memory only
    export_coordinates: bool = False


@dataclass
class SimulationCfg:
    stations: list[str] = field(default_factory=lambda: ["4X1AAA", "4X1BBB"])
    auto_reply: bool = True             # remote stations answer receipts (their operators confirm TX)
    seed: int = 1


@dataclass
class Config:
    gateway: GatewayCfg = field(default_factory=GatewayCfg)
    radio: RadioCfg = field(default_factory=RadioCfg)
    authorization: AuthorizationCfg = field(default_factory=AuthorizationCfg)
    messages: MessagesCfg = field(default_factory=MessagesCfg)
    api: ApiCfg = field(default_factory=ApiCfg)
    telegram: TelegramCfg = field(default_factory=TelegramCfg)
    retention: RetentionCfg = field(default_factory=RetentionCfg)
    simulation: SimulationCfg = field(default_factory=SimulationCfg)
    location: LocationCfg = field(default_factory=LocationCfg)

    @property
    def simulated(self) -> bool:
        return self.radio.transport == "simulation"

    def to_dict(self) -> dict:
        return asdict(self)

    def public_dict(self) -> dict:
        """What the API may show: no file paths of secrets."""
        d = self.to_dict()
        d["telegram"].pop("token_file", None)
        return d


def _section(cls, raw: dict, name: str):
    known = {f.name: f for f in fields(cls)}
    unknown = set(raw) - set(known)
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
                raise ConfigError(f"[{name}] {k}: expected an integer")
        elif isinstance(cur, float):
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise ConfigError(f"[{name}] {k}: expected a number")
            v = float(v)
        elif isinstance(cur, str):
            if not isinstance(v, str):
                raise ConfigError(f"[{name}] {k}: expected a string")
        elif isinstance(cur, list):
            if not isinstance(v, list):
                raise ConfigError(f"[{name}] {k}: expected a list")
        setattr(obj, k, v)
    return obj


def from_dict(raw: dict) -> Config:
    top = {f.name: f for f in fields(Config)}
    unknown = set(raw) - set(top)
    if unknown:
        raise ConfigError(f"unknown section(s) {', '.join(sorted(unknown))}")
    cfg = Config(**{name: _section(top[name].default_factory().__class__, raw.get(name, {}), name)
                    for name in top})
    validate(cfg)
    return cfg


def load(path: str | None) -> Config:
    if not path:
        return from_dict({})
    if tomllib is None:  # pragma: no cover
        raise ConfigError("Python 3.11 or newer is needed to read the configuration")
    with open(path, "rb") as f:
        try:
            raw = tomllib.load(f)
        except tomllib.TOMLDecodeError as e:
            raise ConfigError(f"{path}: {e}") from e
    return from_dict(raw)


_LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def validate(c: Config) -> None:
    from m17link.bearer import encode_callsign
    try:
        encode_callsign(c.gateway.callsign)
    except Exception as e:  # noqa: BLE001
        raise ConfigError(f"[gateway] callsign {c.gateway.callsign!r}: {e}") from e
    if c.radio.transport not in ("simulation", "serial", "tcp"):
        raise ConfigError("[radio] transport: simulation, serial or tcp")
    if c.radio.transport in ("serial", "tcp") and not c.radio.port:
        raise ConfigError(f"[radio] port is required for transport {c.radio.transport}")
    if c.radio.transport == "tcp" and ":" not in c.radio.port:
        raise ConfigError("[radio] port: host:port for transport tcp")
    if c.authorization.mode not in ("manual", "simulated-auto"):
        raise ConfigError("[authorization] mode: manual or simulated-auto")
    if c.authorization.mode == "simulated-auto" and not c.simulated:
        raise ConfigError("[authorization] simulated-auto is only allowed with the simulated radio: "
                          "a real radio needs a person to authorize each transmission")
    if not 1 <= c.messages.max_text_bytes <= 80:
        raise ConfigError("[messages] max_text_bytes: 1..80 (the radio's VD text capacity)")
    if c.messages.queue_limit < 1 or c.messages.per_destination_limit < 1:
        raise ConfigError("[messages] limits must be positive")
    if c.api.bind not in _LOOPBACK and not c.api.allow_public_bind:
        raise ConfigError(f"[api] bind {c.api.bind}: only loopback unless allow_public_bind = true "
                          "(see SECURITY.md; a private network does not replace authentication)")
    if not 1 <= c.api.port <= 65535:
        raise ConfigError("[api] port: 1..65535")
    hosts = c.api.allowed_hosts
    if not hosts or any(not isinstance(h, str) or not h or "*" in h or "/" in h for h in hosts):
        raise ConfigError("[api] allowed_hosts: a list of host names or addresses, no wildcards")
    if c.api.bind not in ("0.0.0.0", "::") and c.api.bind.lower() not in {h.lower() for h in hosts}:
        raise ConfigError(f"[api] allowed_hosts must include the bind address {c.api.bind}")
    if not 0 <= c.api.token_ttl_days <= c.api.token_max_ttl_days or c.api.token_max_ttl_days < 1:
        raise ConfigError("[api] token_ttl_days: 0..token_max_ttl_days (0 = no expiry); token_max_ttl_days >= 1")
    t = c.telegram
    if t.mode not in ("mock", "bot"):
        raise ConfigError("[telegram] mode: mock or bot")
    for lst in (t.allowed_users, t.admins, t.readonly, t.notify_users):
        if any(isinstance(u, bool) or not isinstance(u, int) or u <= 0 for u in lst):
            raise ConfigError("[telegram] user lists hold numeric Telegram user ids only")
    if t.enabled and t.mode == "bot" and not t.token_file:
        raise ConfigError("[telegram] bot mode needs token_file (the token itself is never in this file)")


def read_secret_file(path: str) -> str:
    """A secret from a file that only its owner can read. Refuses group or world access."""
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
# M17Link Gateway configuration (docs/phase10/GATEWAY.md). Secrets are not kept here.
[gateway]
name = "m17link-gateway"
callsign = "N0GW"                 # the gateway radio's callsign
data_dir = "/var/lib/m17link-gateway"
tag = "GW"

[radio]
transport = "simulation"          # simulation | serial | tcp
# port = "/dev/serial/by-id/usb-1a86_USB_Serial-if00-port0"
baudrate = 115200
request_arm = false
# view_url = "http://12.0.0.1"     # the radio's read-only HTTP view (link quality, health), if reachable

[authorization]
mode = "manual"                   # every transmission is authorized by a person

[messages]
max_text_bytes = 80
default_ttl_s = 86400
queue_limit = 500
per_destination_limit = 50

[api]
bind = "127.0.0.1"                # loopback only (SECURITY.md)
port = 8017
allowed_hosts = ["127.0.0.1", "localhost", "::1"]   # Host / Origin allow-list (no wildcards)
token_ttl_days = 90               # new tokens expire after this (0 = never); --ttl-days overrides, up to the max
token_max_ttl_days = 365

[telegram]
enabled = false
mode = "mock"                     # mock | bot
# token_file = "/etc/m17link-gateway/telegram.token"   # chmod 600, owned by m17gw
allowed_users = []
admins = []
readonly = []

[retention]
telemetry_days = 7
events_days = 30
messages_days = 365

[location]
local_display = true              # coordinates in the API
store_history = false             # off: only the newest position of each station, in memory
export_coordinates = false        # coordinates in a backup that is taken away (backup --include-positions)
"""
