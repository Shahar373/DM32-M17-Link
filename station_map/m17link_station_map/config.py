# SPDX-License-Identifier: MIT
"""Configuration: defaults, a JSON file in the data directory, and command-line overrides.

Nothing that turns on location *sharing* is stored here: own-station sharing is always off at start (see
``privacy.py``).
"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
BUNDLED_MAP_DIR = PACKAGE_DIR / "data"


def default_data_dir() -> Path:
    env = os.environ.get("M17LINK_MAP_DATA")
    if env:
        return Path(env)
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "M17Link" / "StationMap"
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "m17link-station-map"


@dataclass
class StatusThresholds:
    current_s: float = 30.0
    recent_s: float = 120.0
    stale_s: float = 600.0

    def check(self) -> None:
        if not 0 < self.current_s < self.recent_s < self.stale_s:
            raise ValueError("thresholds must satisfy 0 < current < recent < stale")


@dataclass
class HistoryConfig:
    real_enabled: bool = False        # history of real (non-simulated) locations: OFF by default
    simulation_enabled: bool = True   # simulated tracks are kept so the demo can show trails and replay
    retention_hours: float = 24.0
    max_points_per_station: int = 20000


@dataclass
class RetentionConfig:
    """Bounded station records (Phase 16.2, K18). Favorites are never archived or deleted.

    * Archiving is NOT a deletion: a station not heard for ``archive_inactive_days`` leaves memory and the map; its
      record, track and settings stay in the database, it is listed under /api/v1/stations-archive and comes back by
      itself when it is heard again (or with the "restore" action). 0 = never.
    * Deleting removes the record and its track. For REAL stations it happens only when the operator sets
      ``delete_inactive_days`` (default 0 = never). SIMULATED stations are demo data: deleted after
      ``simulation_delete_inactive_hours`` (0 = never).
    """
    archive_inactive_days: float = 30.0
    delete_inactive_days: float = 0.0
    simulation_delete_inactive_hours: float = 24.0
    max_sources: int = 256              # per-source counters kept in memory (oldest dropped first)

    def check(self) -> None:
        for k in ("archive_inactive_days", "delete_inactive_days", "simulation_delete_inactive_hours"):
            v = getattr(self, k)
            if not isinstance(v, (int, float)) or v < 0 or v > 36500:
                raise ValueError(f"retention.{k} must be 0..36500 (0 = never)")
        if self.delete_inactive_days and self.archive_inactive_days and \
                self.delete_inactive_days < self.archive_inactive_days:
            raise ValueError("retention.delete_inactive_days must not be shorter than archive_inactive_days")
        if not 16 <= int(self.max_sources) <= 100000:
            raise ValueError("retention.max_sources must be 16..100000")


@dataclass
class Config:
    host: str = "127.0.0.1"
    port: int = 8417
    data_dir: str = ""
    map_dirs: list[str] = field(default_factory=list)
    tile_cache_mb: int = 32
    thresholds: StatusThresholds = field(default_factory=StatusThresholds)
    history: HistoryConfig = field(default_factory=HistoryConfig)
    retention: RetentionConfig = field(default_factory=RetentionConfig)
    allowed_sources: list[str] = field(default_factory=lambda: ["file-replay"])
    simulation_allowed: bool = True
    reject_null_island: bool = True
    max_future_skew_s: float = 120.0
    dedupe_window_s: float = 10.0
    delete_history_on_withdraw: bool = True
    online_tile_sources: list[dict] = field(default_factory=list)  # operator's own, licence is the operator's call
    # Opt-in for the built-in OpenStreetMap street layer. OFF: the page's CSP allows no external tile host at all
    # (apart from the operator's own online_tile_sources above).
    online_maps: bool = False
    ui_token_required: bool | None = None  # None: required automatically when not bound to loopback
    broadcast_interval_s: float = 0.25
    # Extra Host names accepted (e.g. a reverse proxy on the home station that forwards to 127.0.0.1:8417).
    extra_hosts: list[str] = field(default_factory=list)
    # Origins allowed to show the page in an <iframe> (e.g. "http://homestation.local:8080"); default: none.
    frame_ancestors: list[str] = field(default_factory=list)

    @property
    def data_path(self) -> Path:
        return Path(self.data_dir) if self.data_dir else default_data_dir()

    @property
    def db_path(self) -> Path:
        return self.data_path / "station_map.sqlite3"

    @property
    def all_map_dirs(self) -> list[Path]:
        dirs = [Path(d) for d in self.map_dirs] or [self.data_path / "maps"]
        return dirs + [BUNDLED_MAP_DIR]

    def is_loopback(self) -> bool:
        return self.host in ("127.0.0.1", "::1", "localhost")

    def need_ui_token(self) -> bool:
        return (not self.is_loopback()) if self.ui_token_required is None else self.ui_token_required

    def to_dict(self) -> dict:
        return asdict(self)


def _merge(dc, data: dict):
    names = {f.name: f for f in fields(dc)}
    for k, v in data.items():
        if k not in names:
            continue
        cur = getattr(dc, k)
        if hasattr(cur, "__dataclass_fields__") and isinstance(v, dict):
            _merge(cur, v)
        else:
            setattr(dc, k, v)


def load(path: Path | None = None, overrides: dict | None = None) -> Config:
    cfg = Config()
    if overrides and overrides.get("data_dir"):
        cfg.data_dir = str(overrides["data_dir"])
    p = path or (cfg.data_path / "config.json")
    if p.is_file():
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError(f"{p}: the configuration must be a JSON object")
        _merge(cfg, data)
    if overrides:
        _merge(cfg, {k: v for k, v in overrides.items() if v is not None})
    cfg.thresholds.check()
    cfg.retention.check()
    return cfg


def write_example(path: Path) -> None:
    """Write a commented-by-key example configuration (used by INSTALL_MAP)."""
    data = Config().to_dict()
    data.pop("data_dir")
    data["_comment"] = ("M17Link Station Map configuration. Edit and restart. Own-station location sharing is not a "
                        "setting: it is off at every start.")
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
