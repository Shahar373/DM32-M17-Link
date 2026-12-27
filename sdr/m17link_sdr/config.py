# SPDX-License-Identifier: MIT
# Copyright (c) 2026 The DM32-M17-Link Authors
"""Receiver configuration (TOML, no secrets) and the protected Telegram token file.

Default places:
  Windows   %APPDATA%\\M17Link\\sdr_rx.toml           and %APPDATA%\\M17Link\\telegram_token.txt
  others    ~/.config/m17link/sdr_rx.toml           and ~/.config/m17link/telegram_token.txt
The token file is written by the setup wizard only (hidden input, never a command-line argument) and is limited to
the current user: icacls on Windows (inheritance removed, only the user), mode 0600 elsewhere. The configuration
holds the token file's path, never the token. Forwarding is off until the operator enables it, and it needs a
private chat id and at least one allowed source callsign.
"""
from __future__ import annotations

import dataclasses
import os
import pathlib
import re
import subprocess
import sys
import tomllib

from m17link import core  # noqa: E402


def config_dir() -> pathlib.Path:
    if os.name == "nt":
        return pathlib.Path(os.environ.get("APPDATA") or pathlib.Path.home() / "AppData" / "Roaming") / "M17Link"
    return pathlib.Path(os.environ.get("XDG_CONFIG_HOME") or pathlib.Path.home() / ".config") / "m17link"


def default_config_path() -> pathlib.Path:
    return config_dir() / "sdr_rx.toml"


def default_token_path() -> pathlib.Path:
    return config_dir() / "telegram_token.txt"


class ConfigError(ValueError):
    pass


@dataclasses.dataclass
class Receiver:
    source: str = "sdrconnect"          # sdrconnect | soapy | pluto | pluto_iio | file | synthetic
    channel_hz: float = 0.0             # the M17 channel the DM32 transmits on (required)
    sample_rate: float = 250_000.0
    lo_offset_hz: float = 50_000.0      # the SDR is tuned this far below the channel (keeps the DC spike out)
    receiver_name: str = ""             # optional label for notifications; the actual device is always shown
    # SDRconnect
    host: str = "127.0.0.1"
    port: int = 5454
    control: bool = True                # set rate and centre in SDRconnect; false: use what SDRconnect is set to
    lna_state: int = -1                 # -1: leave SDRconnect's RF gain as it is
    device_name: str = ""               # empty: SDRconnect's active receiver (RSP1A, RSP1B, ...)
    device_serial: str = ""             # or choose one by serial number
    reconnect_s: float = 5.0            # a lost receiver or SDRconnect is retried this often (0: stop instead)
    # SoapySDR (SDRplay RSP1A / RSP1B through SoapySDRPlay3, PLUTO through SoapyPlutoSDR)
    soapy_args: str = "driver=sdrplay"
    gain_db: float = -1.0               # -1: AGC
    antenna: str = ""
    ppm: float = 0.0
    bandwidth_hz: float = 0.0
    # ADALM-PLUTO through pyadi-iio (source = "pluto_iio"); the SoapySDR keys above are not used by it
    pluto_uri: str = "ip:192.168.2.1"   # libiio URI: ip:..., usb:..., or "" to let libiio pick
    pluto_gain_mode: str = "slow_attack"  # used when gain_db is -1: manual | slow_attack | fast_attack | hybrid
    pluto_buffer_samples: int = 0       # 0: 50 ms of samples; 32768 was used in the first reception
    # replay
    file: str = ""
    invert: bool = False
    # synthetic source only (Phase 16.2, IR-7): start the generated scene again at its end, so a long synthetic soak
    # (the home station's worker, `m17link_sdr run`) is ONE session instead of a new session after every pass
    synthetic_repeat: bool = False


@dataclasses.dataclass
class Filters:
    allowed_sources: list = dataclasses.field(default_factory=list)       # required to forward anything
    allowed_destinations: list = dataclasses.field(default_factory=list)  # empty: any ("@ALL" for broadcast)
    allowed_can: list = dataclasses.field(default_factory=list)           # empty: any


@dataclasses.dataclass
class Telegram:
    enabled: bool = False
    token_file: str = ""
    chat_id: int = 0
    queue_max: int = 200
    format: str = "detailed"            # detailed (every field, the default) | compact (two lines + the text)


@dataclasses.dataclass
class Logs:
    dir: str = ""                       # default: <config dir>/sessions


@dataclasses.dataclass
class Location:
    # Phase 16 (docs/phase16/GPS_INTEGRATION.md). Location reports a radio sent after its operator turned sharing on
    # are decoded into the session log (LOCATION events). They never go to Telegram.
    decode: bool = True
    store_history: bool = False         # write the coordinates into the session log too; off: only that a report came
    format_b: bool = False              # also accept the 16-byte format B (simulation only: no firmware sends it)
    jsonl: str = ""                     # also append m17link.location.v1 events here for the Station Map; empty: off
    station_id: str = "sdr"             # the producer name the Station Map's allowed_sources must list


@dataclasses.dataclass
class Hd:
    # HD LIVE voice and HD DATA beside M17 (sdr/docs/HD_RECEPTION.md): EXPERIMENTAL, receive only, research use only.
    # HD events go to the session log and never to Telegram.
    enabled: bool = False
    save_dir: str = ""                  # received files and voice recordings are written here; empty: not kept


@dataclasses.dataclass
class Config:
    receiver: Receiver = dataclasses.field(default_factory=Receiver)
    filters: Filters = dataclasses.field(default_factory=Filters)
    telegram: Telegram = dataclasses.field(default_factory=Telegram)
    logs: Logs = dataclasses.field(default_factory=Logs)
    location: Location = dataclasses.field(default_factory=Location)
    hd: Hd = dataclasses.field(default_factory=Hd)
    path: str = ""

    def log_dir(self) -> pathlib.Path:
        return pathlib.Path(self.logs.dir) if self.logs.dir else config_dir() / "sessions"

    def sections(self) -> tuple:
        """[hd] shows up, here and in a written file, only when it was used: without it nothing changes."""
        return ("receiver", "filters", "telegram", "logs", "location") + (("hd",) if self.hd != Hd() else ())

    def public(self) -> dict:
        """The configuration without anything secret (for logs, reports and diagnostics)."""
        d = {k: dataclasses.asdict(getattr(self, k)) for k in self.sections()}
        d["telegram"]["token_file"] = "(set)" if self.telegram.token_file else "(not set)"
        return d


SECTIONS = {"receiver": Receiver, "filters": Filters, "telegram": Telegram, "logs": Logs, "location": Location,
            "hd": Hd}


def from_dict(raw: dict, path: str = "") -> Config:
    cfg = Config(path=path)
    for name, val in raw.items():
        if name not in SECTIONS:
            raise ConfigError(f"unknown section [{name}]")
        cls = SECTIONS[name]
        fields = {f.name: f for f in dataclasses.fields(cls)}
        obj = getattr(cfg, name)
        for k, v in val.items():
            if k not in fields:
                raise ConfigError(f"unknown key {k!r} in [{name}]")
            cur = getattr(obj, k)
            if isinstance(cur, bool):
                if not isinstance(v, bool):
                    raise ConfigError(f"[{name}] {k} must be true or false")
            elif isinstance(cur, float):
                if isinstance(v, bool) or not isinstance(v, (int, float)):
                    raise ConfigError(f"[{name}] {k} must be a number")
                v = float(v)
            elif isinstance(cur, int):
                if isinstance(v, bool) or not isinstance(v, int):
                    raise ConfigError(f"[{name}] {k} must be a whole number")
            elif isinstance(cur, str):
                if not isinstance(v, str):
                    raise ConfigError(f"[{name}] {k} must be text in quotes")
            elif isinstance(cur, list):
                if not isinstance(v, list):
                    raise ConfigError(f"[{name}] {k} must be a list, e.g. [\"4Z5ABC\"]")
            setattr(obj, k, v)
    return cfg


def load(path: str | os.PathLike | None = None) -> Config:
    p = pathlib.Path(path) if path else default_config_path()
    if not p.exists():
        raise ConfigError(f"no configuration at {p}: run SETUP_TELEGRAM.bat (or: python -m m17link_sdr setup)")
    try:
        raw = tomllib.loads(p.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{p}: {e}") from None
    cfg = from_dict(raw, str(p))
    return cfg


def callsign_ok(cs: str) -> bool:
    return cs.upper() in ("@ALL",) or core.addr_encode(cs.upper()) is not None


def validate(cfg: Config, *, for_live: bool = True) -> list[str]:
    """Problems that stop the receiver or forwarding (empty list: fine)."""
    errs = []
    r = cfg.receiver
    if r.source not in ("sdrconnect", "soapy", "pluto", "pluto_iio", "file", "synthetic"):
        errs.append(f"[receiver] source {r.source!r}: use sdrconnect, soapy, pluto, pluto_iio, file or synthetic")
    if for_live and r.source in ("sdrconnect", "soapy", "pluto", "pluto_iio") and not 1e6 <= r.channel_hz <= 6e9:
        errs.append("[receiver] channel_hz is not set to an M17 channel frequency in Hz (e.g. 433475000)")
    if r.sample_rate < 48000:
        errs.append("[receiver] sample_rate must be 48000 or more")
    if abs(r.lo_offset_hz) > r.sample_rate / 2 - 7000:
        errs.append(f"[receiver] lo_offset_hz {r.lo_offset_hz:.0f} puts the channel outside the "
                    f"{r.sample_rate:.0f} S/s band")
    if r.source == "sdrconnect" and r.control and int(r.sample_rate) not in (
            62500, 125000, 250000, 500000, 1000000, 2000000, 6000000, 8000000, 10000000):
        errs.append("[receiver] SDRconnect accepts 62500, 125000, 250000, 500000, 1000000, 2000000, 6000000, "
                    "8000000 or 10000000 S/s (250000 recommended)")
    if r.source == "pluto_iio":
        if r.pluto_gain_mode not in ("manual", "slow_attack", "fast_attack", "hybrid"):
            errs.append(f"[receiver] pluto_gain_mode {r.pluto_gain_mode!r}: use manual, slow_attack, fast_attack or hybrid")
        if r.pluto_buffer_samples < 0 or r.pluto_buffer_samples > 1 << 20:
            errs.append("[receiver] pluto_buffer_samples must be 0 (default) or at most 1048576")
        if r.bandwidth_hz and not 200_000 <= r.bandwidth_hz <= 56_000_000:
            errs.append("[receiver] bandwidth_hz for the Pluto must be 0 (200 kHz) or 200 kHz..56 MHz")
    if r.host not in ("127.0.0.1", "localhost", "::1") and r.source == "sdrconnect":
        errs.append("[receiver] host: only this computer (127.0.0.1) is supported in Milestone A")
    for cs in cfg.filters.allowed_sources:
        if not isinstance(cs, str) or not callsign_ok(cs) or cs.upper() == "@ALL":
            errs.append(f"[filters] allowed_sources: {cs!r} is not a callsign")
    for cs in cfg.filters.allowed_destinations:
        if not isinstance(cs, str) or not callsign_ok(cs):
            errs.append(f"[filters] allowed_destinations: {cs!r} is not a callsign or @ALL")
    for c in cfg.filters.allowed_can:
        if not isinstance(c, int) or not 0 <= c <= 15:
            errs.append(f"[filters] allowed_can: {c!r} is not 0..15")
    t = cfg.telegram
    if t.enabled:
        if not cfg.filters.allowed_sources:
            errs.append("[telegram] enabled, but [filters] allowed_sources is empty: nothing would be forwarded "
                        "(name your own callsign)")
        if not t.chat_id:
            errs.append("[telegram] enabled, but chat_id is not set")
        if not t.token_file:
            errs.append("[telegram] enabled, but token_file is not set")
    if not 1 <= t.queue_max <= 10000:
        errs.append("[telegram] queue_max must be 1..10000")
    if t.format not in ("detailed", "compact"):
        errs.append("[telegram] format must be detailed or compact")
    return errs


# ---- writing (the wizard) ---------------------------------------------------------------------------------------
def _toml_val(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, list):
        return "[" + ", ".join(_toml_val(x) for x in v) + "]"
    s = str(v).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{s}"'


def dumps(cfg: Config) -> str:
    out = ["# M17Link SDR receiver (receive only). No secrets here: the Telegram token is in token_file.", ""]
    for name in cfg.sections():
        out.append(f"[{name}]")
        for f in dataclasses.fields(SECTIONS[name]):
            out.append(f"{f.name} = {_toml_val(getattr(getattr(cfg, name), f.name))}")
        out.append("")
    return "\n".join(out)


def save(cfg: Config, path: str | os.PathLike | None = None) -> pathlib.Path:
    p = pathlib.Path(path or cfg.path or default_config_path())
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(dumps(cfg), encoding="utf-8")
    os.replace(tmp, p)
    cfg.path = str(p)
    return p


# ---- the token file ---------------------------------------------------------------------------------------------
def _user_sid() -> str | None:
    """The current Windows user's SID (whoami prints it the same in every language)."""
    try:
        out = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True, text=True,
                             timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(r"S-1-[0-9-]+", out)
    return m.group(0) if m else None


def restrict_to_user(p: pathlib.Path) -> str:
    """Limit a file to the current user. Returns what was done (for the operator)."""
    if os.name == "nt":
        sid = _user_sid()
        who = f"*{sid}" if sid else os.environ.get("USERNAME", "")
        if not who:
            return "could not restrict the file: the Windows user is unknown"
        r = subprocess.run(["icacls", str(p), "/inheritance:r", "/grant:r", f"{who}:F"],
                           capture_output=True, text=True)
        return "limited to your Windows user (icacls)" if r.returncode == 0 else \
            f"icacls failed ({r.returncode}): the file keeps its inherited permissions"
    os.chmod(p, 0o600)
    return "mode 0600"


# Trustees allowed on the token file besides the user: SYSTEM, Administrators, and OWNER RIGHTS (the file's owner,
# i.e. the user). SDDL aliases and SIDs, so the check does not depend on the Windows display language.
_ACL_OK = {"SY", "S-1-5-18", "BA", "S-1-5-32-544", "OW", "S-1-3-4"}


def _acl_trustees(p: pathlib.Path) -> list[str] | None:
    """SIDs (or SDDL aliases) granted access by the file's DACL, from `icacls /save` (SDDL, language-neutral)."""
    import tempfile
    fd, tmp = tempfile.mkstemp(suffix=".acl")
    os.close(fd)
    try:
        r = subprocess.run(["icacls", str(p), "/save", tmp], capture_output=True, text=True, timeout=10)
        if r.returncode != 0:
            return None
        raw = pathlib.Path(tmp).read_bytes()
    except (OSError, subprocess.TimeoutExpired):
        return None
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    text = raw.decode("utf-16-le", errors="replace") if raw[:2] != b"\xff\xfe" else raw[2:].decode("utf-16-le")
    m = re.search(r"D:[A-Z]*((?:\([^)]*\))*)", text)
    if not m:
        return None
    out = []
    for ace in re.findall(r"\(([^)]*)\)", m.group(1)):
        f = ace.split(";")
        if len(f) >= 6 and f[0] in ("A", "XA"):         # access-allowed ACEs
            out.append(f[5])
    return out


def write_token(token: str, path: str | os.PathLike | None = None) -> tuple[pathlib.Path, str]:
    p = pathlib.Path(path or default_token_path())
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        p.unlink()
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as f:
        f.write(token.strip() + "\n")
    return p, restrict_to_user(p)


def _windows_acl_problems(p: pathlib.Path) -> list[str]:
    trustees = _acl_trustees(p)
    if trustees is None:
        return ["could not read the token file's permissions (icacls /save)"]
    me = _user_sid()
    mine = {me} if me else set()
    # SDDL writes the built-in Administrator and Guest accounts (RID 500/501) as the aliases LA and LG
    if me and me.endswith("-500"):
        mine.add("LA")
    if me and me.endswith("-501"):
        mine.add("LG")
    return [f"the token file is readable by {t} (not only you): run SETUP_TELEGRAM.bat again to rewrite it"
            for t in trustees if t not in _ACL_OK and t not in mine]


def token_file_problems(path: str | os.PathLike) -> list[str]:
    p = pathlib.Path(path)
    if not p.exists():
        return [f"token file not found: {p}"]
    probs = []
    if os.name == "nt":
        probs += _windows_acl_problems(p)
    else:
        st = p.stat()
        if st.st_mode & 0o077:
            probs.append(f"the token file is readable by others (mode {oct(st.st_mode & 0o777)}): chmod 600 it")
        if hasattr(os, "geteuid") and st.st_uid != os.geteuid():
            probs.append("the token file belongs to another user")
    return probs


def read_token(path: str | os.PathLike) -> str:
    p = pathlib.Path(path)
    probs = token_file_problems(p)
    if probs:
        raise ConfigError("; ".join(probs))
    tok = p.read_text(encoding="ascii", errors="strict").strip()
    if not tok:
        raise ConfigError(f"the token file {p} is empty")
    return tok


EXAMPLE = Config(
    receiver=Receiver(channel_hz=433_475_000.0),
    filters=Filters(allowed_sources=["N0CALL"]),
    telegram=Telegram(enabled=False, token_file=str(default_token_path()), chat_id=0))


if __name__ == "__main__":       # print the example configuration
    sys.stdout.write(dumps(EXAMPLE))
