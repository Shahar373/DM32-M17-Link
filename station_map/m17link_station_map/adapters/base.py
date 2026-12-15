# SPDX-License-Identifier: MIT
"""Input adapter interface.

An adapter turns whatever a transport delivers (an SDR decoder event, a gateway contact update, a Studio signal, a
file line) into ``m17link.location.v1`` dicts and hands them to a *sink*: either the engine in the same process or
the HTTP / WebSocket ingest API of a running Station Map. Adapters never fill in missing values: a field the
transport does not carry stays ``None``.
"""
from __future__ import annotations

from typing import Callable, Iterable, Protocol

Sink = Callable[[list[dict]], object]


class LocationAdapter(Protocol):
    name: str          # also the event "source"; it must be on the Station Map allow-list

    def run(self, sink: Sink) -> None:
        """Deliver events to ``sink`` until the input ends or the adapter is stopped."""

    def stop(self) -> None:
        ...


def engine_sink(engine) -> Sink:
    return lambda events: engine.ingest_many(events, "adapter")


def client_sink(client) -> Sink:
    return lambda events: client.send(events)


def batched(items: Iterable[dict], n: int = 500) -> Iterable[list[dict]]:
    buf: list[dict] = []
    for it in items:
        buf.append(it)
        if len(buf) >= n:
            yield buf
            buf = []
    if buf:
        yield buf
