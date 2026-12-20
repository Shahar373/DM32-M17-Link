# SPDX-License-Identifier: MIT
"""Cancellation-safe waiting.

``asyncio.wait_for`` in Python 3.11 (the Python of Raspberry Pi OS 12) can swallow a cancellation that arrives just as
the awaited thing finishes or times out: the caller sees ``TimeoutError`` (or a result) instead of ``CancelledError``,
and a service loop then never stops. Fixed upstream in 3.12. These helpers use ``asyncio.wait``, which always lets the
caller's own cancellation through, and they never leave a waiting task behind.
"""
from __future__ import annotations

import asyncio
from typing import Any, Awaitable


async def wait_event(ev: asyncio.Event, timeout: float) -> bool:
    """True when ``ev`` was set within ``timeout`` seconds, False on timeout."""
    if ev.is_set():
        return True
    t = asyncio.ensure_future(ev.wait())
    try:
        done, _ = await asyncio.wait({t}, timeout=timeout)
    finally:
        if not t.done():
            t.cancel()
    return bool(done)


async def wait_within(aw: Awaitable[Any], timeout: float, *, cancel_on_timeout: bool = True) -> Any:
    """``await aw`` with a time limit. Raises ``asyncio.TimeoutError`` on timeout (after cancelling ``aw`` unless
    ``cancel_on_timeout`` is False, e.g. a transmission that must be left to finish)."""
    t = asyncio.ensure_future(aw)
    try:
        done, _ = await asyncio.wait({t}, timeout=timeout)
    except asyncio.CancelledError:
        if cancel_on_timeout:
            t.cancel()
        raise
    if t in done:
        return t.result()
    if cancel_on_timeout:
        t.cancel()
    raise asyncio.TimeoutError


async def stop_task(task: asyncio.Task | None, timeout: float = 10.0) -> bool:
    """Cancel ``task`` and wait for it to end, at most ``timeout`` seconds. True when it ended. A task that ignores
    its cancellation is left behind (and reported by the caller), never waited for forever."""
    if task is None or task.done():
        return True
    task.cancel()
    done, _ = await asyncio.wait({task}, timeout=timeout)
    if task in done and not task.cancelled():
        try:
            task.exception()             # retrieved, so it is not logged as "never retrieved"
        except asyncio.CancelledError:
            pass
    return bool(done)
