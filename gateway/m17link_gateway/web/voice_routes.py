# SPDX-License-Identifier: MIT
"""Voice messages and file transfers: /api/v1/voice..., /api/v1/transfers/..."""
from __future__ import annotations

from fastapi import Depends, Query, Request
from fastapi.responses import Response

from ..voice import DURATIONS, VoiceError, read_wav, synthetic_speech

MAX_UPLOAD = 8 * 1024 * 1024


async def _body(request: Request, limit: int, ApiError) -> bytes:
    n = int(request.headers.get("content-length") or 0)
    if n > limit:
        raise ApiError(413, "too_large", f"{limit} bytes at most")
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > limit:
            raise ApiError(413, "too_large", f"{limit} bytes at most")
    return bytes(data)


def add_voice_routes(app, gw, viewer, operator, ApiError) -> None:
    v, tr = gw.voice, gw.transfers

    def need_codec():
        if not v.available:
            raise ApiError(503, "codec_unavailable", v.codec.problem)

    @app.get("/api/v1/voice/estimate", tags=["voice"])
    def estimate(codec: int = Query(3200), seconds: float = Query(10, gt=0, le=60), u: dict = Depends(viewer)):
        need_codec()
        if codec not in (3200, 1600):
            raise ApiError(422, "invalid_request", "codec 3200 or 1600")
        return v.estimate(codec, seconds)

    @app.post("/api/v1/voice/synthetic", status_code=201, tags=["voice"])
    def synthetic(to: str, codec: int = Query(3200), seconds: int = Query(5), seed: int = Query(1, ge=0, le=10**6),
                  u: dict = Depends(operator)):
        """A SYNTHETIC test voice message (no recording of a person) to a station. It waits for authorization."""
        need_codec()
        if seconds not in DURATIONS or codec not in (3200, 1600):
            raise ApiError(422, "invalid_request", f"seconds one of {DURATIONS}; codec 3200 or 1600")
        try:
            return v.create(synthetic_speech(seconds, seed), codec, to, f"api:{u['name']}", synthetic=True)
        except VoiceError as e:
            raise ApiError(422, "invalid_voice", str(e)) from None

    @app.post("/api/v1/voice", status_code=201, tags=["voice"])
    async def upload(request: Request, to: str, codec: int = Query(3200), u: dict = Depends(operator)):
        """Body: a PCM WAV file (8-48 kHz, mono or stereo, up to 60 s). Converted to 8 kHz mono and encoded."""
        need_codec()
        if codec not in (3200, 1600):
            raise ApiError(422, "invalid_request", "codec 3200 or 1600")
        data = await _body(request, MAX_UPLOAD, ApiError)
        try:
            pcm = read_wav(data)
            return v.create(pcm, codec, to, f"api:{u['name']}")
        except VoiceError as e:
            raise ApiError(422, "invalid_voice", str(e)) from None

    def _blob(vid):
        try:
            return v.blob(vid)
        except (KeyError, OSError):
            raise ApiError(404, "not_found", "no such voice message") from None

    @app.get("/api/v1/voice/{vid}/wav", tags=["voice"])
    def wav(vid: str, u: dict = Depends(viewer)):
        need_codec()
        blob = _blob(vid)
        try:
            pcm, _meta = v.decode(blob)
        except VoiceError as e:
            raise ApiError(422, "invalid_voice", str(e)) from None
        from ..voice import write_wav
        return Response(write_wav(pcm), media_type="audio/wav",
                        headers={"Content-Disposition": f'attachment; filename="{vid[:12]}.wav"'})

    @app.get("/api/v1/voice/{vid}/vmsg", tags=["voice"])
    def vmsg(vid: str, u: dict = Depends(viewer)):
        return Response(_blob(vid), media_type="application/octet-stream",
                        headers={"Content-Disposition": f'attachment; filename="{vid[:12]}.vmsg"'})

    # ---- transfers --------------------------------------------------------------------------------------------
    def _op(fn, tid, u):
        try:
            return fn(tid, f"api:{u['name']}")
        except KeyError:
            raise ApiError(404, "not_found", "no such transfer") from None
        except ValueError as e:
            raise ApiError(409, "conflict", str(e)) from None

    @app.post("/api/v1/transfers", status_code=201, tags=["transfers"])
    async def send_file(request: Request, to: str, name: str = Query(..., min_length=1, max_length=64),
                        u: dict = Depends(operator)):
        from m17link.bearer import encode_callsign

        from ..transfers import MAX_FILE
        try:
            encode_callsign(to.strip().upper())
        except Exception:  # noqa: BLE001
            raise ApiError(422, "bad_callsign", "not a valid M17 callsign") from None
        data = await _body(request, MAX_FILE, ApiError)
        if not data:
            raise ApiError(422, "invalid_request", "empty file")
        return tr.queue_send(to.strip().upper(), data, name, actor=f"api:{u['name']}")

    @app.post("/api/v1/transfers/{tid}/authorize", tags=["transfers"])
    def t_auth(tid: str, u: dict = Depends(operator)):
        return _op(tr.authorize, tid, u)

    @app.post("/api/v1/transfers/{tid}/cancel", tags=["transfers"])
    def t_cancel(tid: str, u: dict = Depends(operator)):
        return _op(tr.cancel, tid, u)

    @app.post("/api/v1/transfers/{tid}/retry", tags=["transfers"])
    def t_retry(tid: str, u: dict = Depends(operator)):
        return _op(tr.retry, tid, u)

    @app.get("/api/v1/transfers/acks", tags=["transfers"])
    def acks(u: dict = Depends(viewer)):
        return {"pending": tr.pending_acks(), "mode": "auto" if tr.auto else "manual"}

    @app.post("/api/v1/transfers/acks/send", tags=["transfers"])
    def send_acks(u: dict = Depends(operator)):
        """Authorize the acknowledgements this gateway owes (they are transmissions)."""
        try:
            return {"sent": tr.send_acks(f"api:{u['name']}")}
        except ValueError as e:
            raise ApiError(409, "not_armed", str(e)) from None
