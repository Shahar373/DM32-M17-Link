# SPDX-License-Identifier: MIT
"""Wires the gateway together: core, channel services, monitoring, and the optional voice, transfer and quick reply
services. The web layer (web/server.py) and the CLI use this object."""
from __future__ import annotations

import os

from .config import Config
from .core import GatewayCore
from .linkq import LinkQualityService
from .monitor import Monitor


class Gateway:
    def __init__(self, cfg: Config, *, sim_world=None, telegram_api=None, start: bool = True):
        self.cfg = cfg
        self.core = GatewayCore(cfg, sim_world=sim_world)
        self.monitor = Monitor(cfg.gateway.data_dir)
        self.core.monitor = self.monitor
        self.linkq = LinkQualityService(self.core)
        self.core.services.append(self.linkq)
        self.telegram = None
        if cfg.telegram.enabled:
            from .telegram import TelegramService
            self.telegram = TelegramService(self.core, cfg.telegram, api=telegram_api)
            self.core.register_channel("telegram", self.telegram)
        self.voice = self.transfers = self.qr = None
        try:
            from .transfers import TransferService
            self.transfers = TransferService(self.core)
            self.core.services.append(self.transfers)
        except ImportError:  # pragma: no cover - optional during development
            pass
        try:
            from .voice import VoiceService
            self.voice = VoiceService(self.core, self.transfers)
        except ImportError:  # pragma: no cover
            pass
        try:
            from .qr_profiles import QuickReplyProfiles
            self.qr = QuickReplyProfiles(self.core)
        except ImportError:  # pragma: no cover
            pass
        # K12 (Phase 16.2): tell the operator about tokens that only expire because of the upgrade grace
        from . import auth as _A
        self.legacy_token_notice = _A.legacy_notice(self.core.db)
        if self.legacy_token_notice:
            import sys
            print(f"WARNING: {self.legacy_token_notice}", file=sys.stderr, flush=True)
            self.core.db.system_event("warning", "auth.legacy_tokens", self.legacy_token_notice)
        if start:
            self.core.start()

    @property
    def db(self):
        return self.core.db

    def files_dir(self, sub: str) -> str:
        p = os.path.join(self.cfg.gateway.data_dir, sub)
        os.makedirs(p, mode=0o750, exist_ok=True)
        return p

    def stop(self) -> None:
        self.core.stop()
