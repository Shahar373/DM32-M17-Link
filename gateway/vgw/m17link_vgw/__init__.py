# SPDX-License-Identifier: MIT
"""M17Link vehicle gateway (G-series, branch feature/gateway).

An asyncio service for a Raspberry Pi 5 in a vehicle: a replaceable radio backend (simulator, ADALM-PLUTO, split
SDR, DM32 over serial), a half-duplex TX scheduler with a safety gate, store-and-forward messaging, voice messages,
station locations, Telegram (mock in tests) and a web control application.

It reuses the project's proven code instead of duplicating it (gateway/docs/architecture/REUSE_MATRIX.md):
the C core modem through ``m17link.core``, the SDR decoder ``m17link_sdr.decoder``, ``m17link.location``,
``m17link.vdata``, ``m17link.voice_msg`` (Codec 2), the Station Map MBTiles reader and, for the DM32 backend, the
Phase 10 gateway's ``RadioAdapter``.
"""
__version__ = "0.1.0"

from . import _paths  # noqa: F401  (makes the repository's sibling packages importable from a checkout)
