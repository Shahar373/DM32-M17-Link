# SPDX-License-Identifier: MIT
"""Path B, host side: Codec 2 frames of a Gateway voice message -> segments of KISS port 2 stream frames.

Pure planning, no I/O. The radio caps one host stream at ``max_tx_seconds`` (10 s on the documented firmware; the transmit watchdog
also ends a stream whose host frame is 80 ms late), so a longer message is cut into segments that each get their own LSF and EOS,
sent one after the other with a fresh arming check between them. A segment boundary is audible as a short gap; nothing is resent
automatically (project rule): a failed segment ends the message and the rest is reported as not sent.

Frame units: one M17 stream frame is 40 ms and carries 16 payload bytes. 3200: two 8-byte Codec 2 frames (20 ms each). 1600: one
8-byte Codec 2 frame (40 ms) and 8 bytes of the data half, which the Gateway leaves zero (no text rides on a voice message).
"""
from __future__ import annotations

import dataclasses

FRAME_S = 0.04
CODEC_BYTES = {3200: 16, 1600: 8}                 # codec bytes per 40 ms stream frame
DATA_TYPE = {3200: 2, 1600: 3}
MARGIN_FRAMES = 2                                  # the radio stops a stream at (frames + 2) x 40 ms > max_tx


class VoiceTxError(ValueError):
    pass


@dataclasses.dataclass
class Segment:
    index: int
    count: int
    lsf: bytes
    payloads: list[bytes]

    @property
    def seconds(self) -> float:
        return len(self.payloads) * FRAME_S


def frames_per_segment(max_tx_s: float) -> int:
    n = int(max_tx_s / FRAME_S) - MARGIN_FRAMES - 1
    if n < 5:
        raise VoiceTxError(f"the radio's transmit limit ({max_tx_s:g} s) is too short for a voice stream")
    return n


def plan(codec: bytes, mode: int, src: str, dst: str, max_tx_s: float, *, can: int = 0) -> list[Segment]:
    from m17link.bearer import make_lsf
    per = CODEC_BYTES.get(mode)
    if per is None:
        raise VoiceTxError(f"unsupported Codec 2 mode {mode}")
    if not codec or len(codec) % per:
        raise VoiceTxError(f"{len(codec)} codec bytes is not a whole number of {per}-byte stream frames")
    pay = [codec[i:i + per] + (bytes(8) if mode == 1600 else b"") for i in range(0, len(codec), per)]
    n = frames_per_segment(max_tx_s)
    chunks = [pay[i:i + n] for i in range(0, len(pay), n)]
    if len(chunks) > 1 and len(chunks[-1]) < 5:               # never a click-sized tail: borrow from the previous segment
        chunks[-2], chunks[-1] = chunks[-2][:-5 + len(chunks[-1])], chunks[-2][-5 + len(chunks[-1]):] + chunks[-1]
    lsf = make_lsf(dst, src, stream=True, data_type=DATA_TYPE[mode], can=can)
    return [Segment(i, len(chunks), lsf, c) for i, c in enumerate(chunks)]
